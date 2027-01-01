"""The filing and its index entries commit together. One connection per request."""
import hashlib
import os
import re
import sqlite3
import unicodedata
from html.parser import HTMLParser
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).parent
FORMS = ("10-K", "10-Q", "8-K", "20-F", "6-K", "S-1", "DEF 14A", "13F-HR")
ALLOWED = set(FORMS) | {f + "/A" for f in FORMS}


SCHEMA_VERSION = 2


def connect(path=None, *, readonly=False) -> sqlite3.Connection:
    path = path or os.getenv("EDGAR_DB", "edgar.db")
    target = Path(path).resolve().as_uri()+"?mode=ro" if readonly else path
    db = sqlite3.connect(target, timeout=20, uri=readonly)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if readonly:
            db.execute("PRAGMA query_only=ON")
            if version != SCHEMA_VERSION:
                raise RuntimeError("Snapshot schema version is unsupported")
            return db
        if version == 0:
            db.execute("PRAGMA auto_vacuum=INCREMENTAL")
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript((ROOT / "001.sql").read_text())
            version = 1
        if version == 1:
            db.executescript((ROOT / "002.sql").read_text())
            version = 2
        if version != SCHEMA_VERSION:
            raise RuntimeError("Unsupported schema version")
        return db
    except BaseException:
        db.close()
        raise


@contextmanager
def read_snapshot(db):
    """A nested SQLite read transaction without committing caller writes."""
    db.execute("SAVEPOINT edgardb_read")
    try:
        yield
    finally:
        db.execute("RELEASE edgardb_read")


def clean(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).replace("\xad", "").split())


class Reader(HTMLParser):
    skip = {"head", "script", "style", "ix:hidden", "ix:header", "noscript", "svg"}
    blocks = set("p div tr br li h1 h2 h3 h4 h5 table hr page".split())

    def __init__(self):
        super().__init__()
        self.hidden = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        props = dict(attrs)
        if tag in self.skip or "display:none" in (props.get("style") or "").lower().replace(" ", ""):
            if tag not in {"br", "img", "input", "hr", "meta", "link"}:
                self.hidden.append(tag)
        elif self.hidden and tag == self.hidden[-1]:
            self.hidden.append(tag)
        elif not self.hidden:
            if tag in self.blocks:
                self.parts.append("\n")
            elif tag in {"td", "th"}:
                self.parts.append(" ")

    def handle_endtag(self, tag):
        if self.hidden:
            if self.hidden[-1] == tag:
                self.hidden.pop()
        elif tag in self.blocks:
            self.parts.append("\n")
        elif tag in {"td", "th"} or ":" in tag and not tag.startswith("ix:"):
            self.parts.append(" ")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def parse(html: str, form: str) -> list[tuple[str, str]]:
    reader = Reader()
    reader.feed(re.sub(r"[\r\n]+", " ", html) if re.search(r"<(?:div|p|tr|h[1-6])\b", html, re.I) else html)
    reader.close()
    result = []
    section, part = "Overview", ""
    for line in "".join(reader.parts).splitlines():
        line = clean(line)
        if not line or re.fullmatch(r"(?:\d+|table of contents)", line, re.I):
            continue
        if re.match(r"^part ii\b", line, re.I):
            part = "II"
        match = re.match(r"^item\s*(\d{1,2}(?:\.\d{2}|[a-z])?)\b", line, re.I)
        if match and len(line) < 200:
            code = match[1].upper()
            section = f"Item {code}"
            if form.startswith("10-Q"):
                section = f"Part {part or 'I'} · {section}"
            if code == "1A":
                section = "Risk factors"
            if (form.startswith("10-K") and code == "7") or (form.startswith("10-Q") and code == "2" and not part):
                section = "Management discussion"
        elif len(line) < 120 and re.match(r"^risk factors\b", line, re.I):
            section = "Risk factors"
        elif len(line) < 160 and re.match(r"^management.s discussion", line, re.I):
            section = "Management discussion"
        for pos in range(0, len(line), 4000):
            result.append((section, line[pos:pos+4000]))
    if not result:
        raise ValueError("Empty filing")
    return result


def save(db, cik, accession, form, filed, report, url, passages, sample=False, *, source=None):
    digest = hashlib.sha256(repr(passages).encode()).hexdigest()
    with db:
        if not db.in_transaction:
            db.execute("BEGIN IMMEDIATE")
        old = db.execute("SELECT digest,sample,cik,form,filed,report,url FROM filing WHERE id=?", (accession,)).fetchone()
        if old and sample and not old["sample"]:
            return False
        if old and old["cik"] != cik:
            raise ValueError("Accession already belongs to a different issuer")
        if source is not None:
            from .evidence import record
            record(db,accession,*source)
        if old and old["digest"] == digest and old["sample"] == sample:
            metadata = (form, filed, report, url)
            if tuple(old[k] for k in ("form", "filed", "report", "url")) == metadata:
                return False
            # Correct source metadata without deleting unchanged passages and vectors.
            db.execute("UPDATE filing SET form=?,filed=?,report=?,url=?,ingested=CURRENT_TIMESTAMP WHERE id=?",
                       (*metadata, accession))
            return True
        if not sample:
            db.execute("DELETE FROM fact WHERE cik=? AND accession=? AND source='sample'", (cik, accession))
        db.execute("DELETE FROM filing WHERE id=?", (accession,))
        db.execute("""INSERT INTO filing(id,cik,form,filed,report,url,digest,sample)
                      VALUES(?,?,?,?,?,?,?,?)""", (accession, cik, form, filed, report, url, digest, sample))
        db.executemany("INSERT INTO passage(filing,section,body) VALUES(?,?,?)",
                       ((accession, s, b) for s, b in passages))
    return True


def audit_index(db):
    """Validate database and external-content FTS consistency without repair.

    FTS5's rank=1 integrity check compares the inverted index with the
    external passage table; counting rows in an external-content FTS table
    alone would not detect missing postings. Run with no ingestion writer.
    """
    checks = {}
    db.execute("SAVEPOINT edgardb_audit")
    try:
        messages = [row[0] for row in db.execute("PRAGMA integrity_check")]
        checks["sqlite"] = {"ok": messages == ["ok"], "messages": messages}
        violations = [list(row) for row in db.execute("PRAGMA foreign_key_check")]
        checks["foreign_keys"] = {"ok": not violations, "violations": violations}
        try:
            db.execute("INSERT INTO corpus(corpus,rank) VALUES('integrity-check',1)")
            checks["fts"] = {"ok": True}
        except sqlite3.DatabaseError as exc:
            checks["fts"] = {"ok": False, "message": str(exc)}
        counts = {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                  for table in ("company", "filing", "passage", "fact")}
        return {"ok": all(check["ok"] for check in checks.values()),
                "checks": checks, "counts": counts}
    finally:
        db.execute("ROLLBACK TO edgardb_audit")
        db.execute("RELEASE edgardb_audit")
