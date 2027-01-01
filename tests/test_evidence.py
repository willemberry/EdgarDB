import tempfile
import unittest
from pathlib import Path
from edgardb.evidence import known, record, utc, cache_text
from edgardb.store import connect, save


class Evidence(unittest.TestCase):
    def test_visibility(self):
        with connect(":memory:") as db:
            self.addCleanup(db.close)
            early="2024-01-01T05:00:00Z"
            late="2024-01-01T06:00:00Z"
            future="2090-01-01T00:00:00Z"
            self.assertEqual(utc(early),utc("2024-01-01T00:00:00-05:00"))
            with self.assertRaises(ValueError):
                utc("2024-01-01")
            record(db,"a","hash",early)
            self.assertIsNone(known(db,"a",future,future))
            with self.assertRaises(ValueError):
                record(db,"a","hash",late,early,"source")
            record(db,"a","hash",early,late,"source")
            self.assertIsNone(known(db,"a",early,future))
            self.assertIsNone(known(db,"a",late,late))
            self.assertEqual(known(db,"a",late,future)["evidence"],"source")

    def test_cache(self):
        with tempfile.TemporaryDirectory() as root:
            key=cache_text(root,"body")
            self.assertEqual(key,cache_text(root,"body"))
            self.assertEqual(len(list(Path(root).iterdir())),1)
            (Path(root)/key).write_text("corrupt")
            with self.assertRaises(ValueError):
                cache_text(root,"body")

    def test_rollback(self):
        db=connect(":memory:")
        self.addCleanup(db.close)
        with self.assertRaises(ValueError):
            save(db,1,"a","10-K","2024-01-01","","url",[("s","p")],source=("hash","invalid"))
        self.assertEqual(db.execute("SELECT count(*) FROM filing").fetchone()[0],0)


class Restore(unittest.TestCase):
    def test_restore_and_refuse_overwrite(self):
        from edgardb.operations import create_snapshot, restore_snapshot
        from edgardb.sec import demo
        from contextlib import closing
        with tempfile.TemporaryDirectory() as folder:
            snap=Path(folder)/"vintage"
            dest=Path(folder)/"restored.db"
            with closing(connect(":memory:")) as db:
                demo(db)
                create_snapshot(db,snap)
            result=restore_snapshot(snap,dest)
            with closing(connect(dest)) as db:
                self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0],"wal")
                self.assertEqual(db.execute("SELECT count(*) FROM filing").fetchone()[0],result["counts"]["filing"])
            with self.assertRaises(FileExistsError):
                restore_snapshot(snap,dest)
            (snap/"index.sqlite").write_bytes(b"bad")
            with self.assertRaises(ValueError):
                restore_snapshot(snap,Path(folder)/"corrupt")
            self.assertFalse((Path(folder)/"corrupt").exists())
