"""Preserve source versions separately from normalized FTS passages."""
import hashlib
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path


def utc(value):
    stamp=datetime.fromisoformat(value.replace("Z","+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("Require an explicit timestamp offset")
    return stamp.astimezone(timezone.utc).isoformat(timespec="microseconds")


def cache_text(root, text):
    """Atomic content-addressed UTF-8 cache. Only trusted operator selects root."""
    data=text.encode()
    digest=hashlib.sha256(data).hexdigest()
    if root:
        directory=Path(root)
        directory.mkdir(parents=True,exist_ok=True)
        target=directory/digest
        if target.exists():
            if target.read_bytes()!=data:
                raise ValueError("Corrupted source cache")
        else:
            with tempfile.NamedTemporaryFile(dir=directory,delete=False) as f:
                try:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
                    f.close()
                    os.replace(f.name,target)
                finally:
                    Path(f.name).unlink(missing_ok=True)
    return digest


def record(db, accession, digest, accepted=None, public=None, evidence=None):
    if bool(public)!=bool(evidence):
        raise ValueError("Public timestamp requires a supporting source")
    accepted=utc(accepted) if accepted else None
    public=utc(public) if public else None
    if accepted and public and public<accepted:
        raise ValueError("Publication precedes acceptance")
    db.execute("""CREATE TABLE IF NOT EXISTS source_version(
        accession TEXT, digest TEXT, accepted TEXT, public TEXT, evidence TEXT, observed TEXT,
        PRIMARY KEY(accession,digest,observed)) WITHOUT ROWID""")
    db.execute("INSERT INTO source_version VALUES(?,?,?,?,?,?)",
        (accession,digest,accepted,public,evidence,utc(datetime.now(timezone.utc).isoformat())))


def known(db, accession, public_by, observed_by):
    """Return only source versions with evidence for BOTH time boundaries."""
    rows=db.execute("""SELECT * FROM source_version WHERE accession=? AND public<=?
        AND observed<=? AND evidence IS NOT NULL ORDER BY observed DESC LIMIT 1""",
        (accession,utc(public_by),utc(observed_by))).fetchone()
    return dict(rows) if rows else None
