"""Capture immutable database vintages and perform bounded index maintenance."""
import hashlib
import json
import shutil
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .store import connect, SCHEMA_VERSION


DB_NAME = "index.sqlite"
MANIFEST = "manifest.json"
TABLES = ("company", "filing", "passage", "fact", "passage_vector")


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while block := file.read(1024*1024):
            digest.update(block)
    return digest.hexdigest()


def counts(db):
    return {table:db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in TABLES}


def create_snapshot(db, destination):
    """Publish a self-contained SQLite backup and checksum manifest.

    The backup captures a consistent dataset vintage within the recorded
    interval. It cannot recreate an earlier database state retroactively.
    """
    if db.in_transaction:
        raise ValueError("Snapshot requires a connection without an active transaction")
    dest = Path(destination).resolve()
    if dest.exists():
        raise FileExistsError(f"Snapshot already exists: {dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=".edgardb-snapshot-", dir=dest.parent))
    try:
        started = datetime.now(timezone.utc).isoformat()
        file = temp/DB_NAME
        with closing(sqlite3.connect(file)) as target:
            db.backup(target, pages=256, sleep=.05)
            target.execute("PRAGMA journal_mode=DELETE")
            if target.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise RuntimeError("Snapshot database quick_check failed")
            manifest = dict(format="edgardb-snapshot-v1", schema=SCHEMA_VERSION,
                            capture_started=started, capture_completed=datetime.now(timezone.utc).isoformat(),
                            counts=counts(target))
        manifest.update(sha256=sha256_file(file), bytes=file.stat().st_size)
        (temp/MANIFEST).write_text(json.dumps(manifest, indent=2)+"\n",encoding="utf-8")
        if dest.exists():
            raise FileExistsError(f"Snapshot already exists: {dest}")
        temp.rename(dest)
        return manifest
    finally:
        if temp.exists():
            shutil.rmtree(temp)


def verify_snapshot(directory):
    path = Path(directory).resolve()
    manifest = json.loads((path/MANIFEST).read_text(encoding="utf-8"))
    file = path/DB_NAME
    if manifest.get("format") != "edgardb-snapshot-v1" or manifest.get("schema") != SCHEMA_VERSION:
        raise ValueError("Unsupported snapshot format/schema")
    if file.stat().st_size != manifest.get("bytes") or sha256_file(file) != manifest.get("sha256"):
        raise ValueError("Snapshot size/checksum mismatch")
    # A captured backup is standalone, not a live WAL database.
    if any(Path(str(file)+suffix).exists() for suffix in ("-wal","-shm","-journal")):
        raise ValueError("Unexpected live journal files in snapshot")
    with closing(connect(file, readonly=True)) as db:
        if counts(db) != manifest.get("counts"):
            raise ValueError("Snapshot count mismatch")
    return manifest


def compact_index(db, *, merge_pages=128, vacuum_pages=128):
    """Request incremental FTS merge work and optional incremental vacuum."""
    if not 1 <= merge_pages <= 4096 or not 0 <= vacuum_pages <= 4096:
        raise ValueError("Maintenance page budgets outside allowed range")
    if db.in_transaction:
        raise ValueError("Compaction requires an independent writer")
    def page_stats():
        return {key:db.execute("PRAGMA "+key).fetchone()[0]
                for key in ("page_count","freelist_count","page_size","auto_vacuum")}
    before=page_stats()
    with db:
        # FTS5 positive merge budget merges segments if eligible; no OPTIMIZE.
        db.execute("INSERT INTO corpus(corpus,rank) VALUES('merge',?)",(merge_pages,))
    if vacuum_pages and before["auto_vacuum"]==2:
        db.execute(f"PRAGMA incremental_vacuum({vacuum_pages})").fetchall()
    after=page_stats()
    checkpoint=list(db.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone())
    return dict(before=before,after=after,merge_pages=merge_pages,vacuum_pages=vacuum_pages,
                vacuum_supported=before["auto_vacuum"]==2,
                checkpoint=dict(busy=checkpoint[0],log_frames=checkpoint[1],checkpointed_frames=checkpoint[2]))


def restore_snapshot(directory, destination):
    """Audit a private copy and publish without replacing an existing database."""
    import os
    from .store import audit_index
    manifest=verify_snapshot(directory)
    dest=Path(destination).absolute()
    if any(os.path.lexists(str(dest)+suffix) for suffix in ("","-wal","-shm","-journal")):
        raise FileExistsError("Restore requires an unused database path")
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix=".restore-") as temp:
        staged=Path(temp)/DB_NAME
        shutil.copyfile(Path(directory)/DB_NAME,staged)
        staged.chmod(0o600)
        if sha256_file(staged)!=manifest["sha256"]:
            raise ValueError("Snapshot changed during restore")
        with closing(connect(staged)) as db:
            if not audit_index(db)["ok"]:
                raise ValueError("Restored database failed integrity checks")
            if db.execute("PRAGMA journal_mode=WAL").fetchone()[0]!="wal":
                raise RuntimeError("Could not enable WAL")
        with staged.open("rb") as f:
            os.fsync(f.fileno())
        os.link(staged,dest)
    return dict(source_sha256=manifest["sha256"],counts=manifest["counts"],wal=True)
