"""Evidence-backed issuer intervals and append-only observation revisions."""
from datetime import date
from decimal import Decimal
import re

from .store import read_snapshot


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS issuer_interval(
        ticker TEXT, cik INTEGER, since TEXT, until TEXT, evidence TEXT,
        PRIMARY KEY(ticker,since)) WITHOUT ROWID""")
    db.execute("""CREATE TABLE IF NOT EXISTS fact_history(
        cik INTEGER, metric TEXT, concept TEXT, unit TEXT, start TEXT, end TEXT,
        filed TEXT, accession TEXT, val TEXT, source TEXT, priority INTEGER,
        first_seen TEXT DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(cik,metric,concept,unit,start,end,filed,accession,val,source))
        WITHOUT ROWID""")


def register(db, ticker, cik, since, until, evidence):
    """Record an inclusive interval from a reviewed primary filing."""
    if not re.fullmatch(r"[A-Z0-9-]{1,16}", ticker) or type(cik) is not int or cik <= 0:
        raise ValueError("Invalid issuer")
    since, until = (date.fromisoformat(x).isoformat() for x in (since, until))
    with db:
        db.execute("BEGIN IMMEDIATE")
        initialize(db)
        if since > until or not db.execute(
            "SELECT 1 FROM filing WHERE id=? AND cik=? AND sample=0",
            (evidence, cik)).fetchone():
            raise ValueError("Invalid interval or missing primary evidence")
        if db.execute("SELECT 1 FROM issuer_interval WHERE ticker=? AND since<=? AND until>=?",
                      (ticker, until, since)).fetchone():
            raise ValueError("Overlapping ticker assignment")
        db.execute("INSERT INTO issuer_interval VALUES(?,?,?,?,?)", (ticker,cik,since,until,evidence))


def resolve(db, ticker, cutoff):
    cutoff = date.fromisoformat(cutoff).isoformat()
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='issuer_interval'").fetchone():
        row = db.execute("SELECT * FROM issuer_interval WHERE ticker=? AND ? BETWEEN since AND until",
                         (ticker.upper(),cutoff)).fetchone()
        if row:
            return dict(row)
    raise LookupError("No reviewed ticker interval at cutoff")


def archive(db, cik):
    """Run inside the fact refresh transaction before and after replacement."""
    initialize(db)
    db.execute("""INSERT INTO fact_history
        (cik,metric,concept,unit,start,end,filed,accession,val,source,priority)
        SELECT * FROM fact WHERE cik=? AND source='companyfacts'
        ON CONFLICT DO NOTHING""", (cik,))


def revisions(db, cik, metric, end, as_of, unit="USD"):
    end, as_of = (date.fromisoformat(x).isoformat() for x in (end,as_of))
    with read_snapshot(db):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='fact_history'").fetchone():
            raise LookupError("Refresh Company Facts to initialize observation history")
        rows = db.execute("""SELECT h.*, f.form FROM fact_history h LEFT JOIN filing f
            ON f.id=h.accession AND f.cik=h.cik AND f.filed=h.filed
            WHERE h.cik=? AND h.metric=? AND h.end=? AND h.filed<=? AND h.unit=?
            AND h.end<=h.filed AND h.start<=h.end
            ORDER BY h.concept,h.start,h.filed,h.accession,h.val LIMIT 501""",
            (cik,metric,end,as_of,unit)).fetchall()
        if len(rows)>500:
            raise ValueError("Too many revisions")
        prior = {}
        result = []
        for row in rows:
            key = row["concept"],row["start"]
            old = prior.get(key)
            changed = old is not None and Decimal(old["val"]) != Decimal(row["val"])
            result.append(dict(row, amendment=None if not row["form"] else row["form"].endswith("/A"),
                changed=changed, previous_accession=old["accession"] if old else None,
                same_day=bool(old and old["filed"]==row["filed"])))
            prior[key] = row
        return result
