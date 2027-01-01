"""Release-candidate behavior and fault-injection regression tests."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sqlite3

from edgardb.api import dispatch
from edgardb.research import search, fuse_rankings
from edgardb.store import connect, save, audit_index
from edgardb.vectors import sync_vectors
from edgardb.operations import create_snapshot, verify_snapshot


class ReleaseCandidateTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.path = Path(self.root.name)/"index.db"
        self.db = connect(self.path)
        self.addCleanup(self.db.close)
        with self.db:
            self.db.executemany("INSERT INTO company(ticker,cik,name) VALUES(?,?,?)",
                                [("AAA",1,"Alpha"),("BBB",2,"Beta")])
        self.put("one",1,"2024-01-01",[("Risk","debt interest rate liquidity"),
                                       ("Risk","tariffs and supply chain")])
        self.put("two",2,"2025-01-01",[("Risk","debt leverage"),("Risk","interest rate")])

    def put(self,a,cik,filed,body):
        return save(self.db,cik,a,"10-K",filed,"2023-12-31","url",body)

    def test_fusion_or_channels_and_date_filter(self):
        sync_vectors(self.db)
        r = dispatch(self.db,"/search",dict(q="debt liquidity",mode="fusion",pool="20",weight=".9",end="2024-12-31"))
        self.assertTrue(r["items"])
        self.assertTrue(all(x["ticker"]=="AAA" for x in r["items"]))
        self.assertEqual(r["retrieval"]["scope"],"independent_rrf")
        self.assertEqual(r["retrieval"]["vector"]["indexed"],2)
        self.assertEqual(len({x["passage_id"] for x in r["items"]}),len(r["items"]))
        self.assertTrue(all(x["ranks"] for x in r["items"]))
        self.assertEqual(search(self.db,"debt liquidity",mode="fusion",weight=1)["retrieval"]["vector"],None)
        self.assertEqual([x["passage_id"] for x in search(self.db,"debt liquidity",mode="fusion",weight=1)["items"]],
                         [x["passage_id"] for x in search(self.db,"debt liquidity",mode="ranked")["items"]])

    def test_fusion_partial_coverage_and_pagination(self):
        sync_vectors(self.db,max_passages=1)
        r = search(self.db,"debt interest",mode="fusion",limit=1,pool=2)
        self.assertTrue(r["retrieval"]["vector"]["approximate"])
        all_rows = search(self.db,"debt interest",mode="fusion",limit=10,pool=2)
        last_page = search(self.db,"debt interest",mode="fusion",limit=10,offset=1,pool=2)
        self.assertEqual(r["items"]+last_page["items"],all_rows["items"])
        for params in ({"pool":"0"},{"pool":"513"},{"weight":"nan"}):
            with self.assertRaises(ValueError):
                dispatch(self.db,"/search",dict(q="debt",mode="fusion",**params))

    def test_rrf_dedupe_and_rank_provenance(self):
        a,b = {"passage_id":1,"ticker":"AAA"},{"passage_id":2,"ticker":"AAA"}
        result = fuse_rankings([a,b],[b,b,a],.5)
        self.assertEqual(len(result),2)
        self.assertEqual(result[0]["passage_id"],2)
        self.assertEqual(result[0]["ranks"],{"lexical":2,"dense":1})
        self.assertNotIn("score",a)

    def test_failed_refresh_preserves_old_index_and_embeddings(self):
        sync_vectors(self.db)
        before = search(self.db,"debt",mode="vector")
        with self.assertRaises(sqlite3.IntegrityError):
            self.put("one",1,"2026-01-01",[("Risk","replacement"),("Risk",None)])
        self.assertEqual(search(self.db,"debt",mode="vector"),before)
        self.assertEqual(search(self.db,"replacement")["total"],0)
        self.assertTrue(audit_index(self.db)["ok"])

    def test_metadata_correction_preserves_embeddings_and_date_cutoff(self):
        sync_vectors(self.db)
        old = self.db.execute("SELECT id FROM passage WHERE filing='one' ORDER BY id").fetchall()
        self.assertTrue(self.put("one",1,"2026-01-01",[("Risk","debt interest rate liquidity"),
                                                       ("Risk","tariffs and supply chain")]))
        self.assertEqual(old,self.db.execute("SELECT id FROM passage WHERE filing='one' ORDER BY id").fetchall())
        self.assertEqual(self.db.execute("SELECT count(*) FROM passage_vector").fetchone()[0],4)
        self.assertEqual(search(self.db,"tariffs",mode="fusion",end="2025-12-31",ticker="AAA")["total"],0)
        with self.assertRaises(ValueError):
            self.put("one",2,"2026-01-01",[("Risk","wrong issuer")])

    def test_vector_batch_rollback_and_resume(self):
        import edgardb.vectors as v
        real = v.encode
        def failing(text,np):
            if "tariffs" in text:
                raise RuntimeError("injected encoder interruption")
            return real(text,np)
        with patch.object(v,"encode",side_effect=failing):
            with self.assertRaises(RuntimeError):
                sync_vectors(self.db,batch_size=2)
        self.assertEqual(self.db.execute("SELECT count(*) FROM passage_vector").fetchone()[0],0)
        self.assertTrue(sync_vectors(self.db,batch_size=2)["complete"])

    def test_failed_snapshot_publication_leaves_no_destination(self):
        dest = Path(self.root.name)/"snapshot"
        with patch("edgardb.operations.sha256_file",side_effect=OSError("injected failure")):
            with self.assertRaises(OSError):
                create_snapshot(self.db,dest)
        self.assertFalse(dest.exists())
        self.assertEqual(list(dest.parent.glob(".edgardb-snapshot-*")),[])
        self.assertEqual(create_snapshot(self.db,dest),verify_snapshot(dest))


if __name__ == "__main__":
    unittest.main()
