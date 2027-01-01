import contextlib
import io
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from edgardb import api, cli
from edgardb.finance import statements
from edgardb.operations import compact_index, create_snapshot, verify_snapshot, DB_NAME
from edgardb.research import search
from edgardb.sec import demo
from edgardb.store import audit_index, connect, ROOT, save
from edgardb.vectors import MODEL, encode, sync_vectors


class PersistentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/"live.db"
        self.db = connect(self.path)
        self.addCleanup(self.db.close)
        with self.db:
            self.db.executemany("INSERT INTO company(ticker,cik,name) VALUES(?,?,?)",
                                [("AAA",1,"Alpha"),("BBB",2,"Beta")])
        self.save(1,"one","2024-01-01",["cybersecurity incident","operating margin"])
        self.save(2,"two","2025-01-01",["cybersecurity incident response","interest debt"])

    def save(self,cik,accession,date,bodies):
        return save(self.db,cik,accession,"10-K",date,date,"url",[("Risk",s) for s in bodies])

    def test_resume_and_exact_rank_across_reopen(self):
        result=sync_vectors(self.db,max_passages=2,batch_size=1)
        self.assertEqual(result["indexed"],2)
        self.assertFalse(result["complete"])
        r=search(self.db,"cybersecurity incident",mode="vector")
        self.assertEqual(r["retrieval"]["indexed"],2)
        self.assertTrue(r["retrieval"]["approximate"])
        self.assertEqual(r["items"][0]["id"],"one")
        self.assertTrue(sync_vectors(self.db,max_passages=10)["complete"])
        self.assertEqual(sync_vectors(self.db,max_passages=10)["built"],0)
        with contextlib.closing(connect(self.path)) as other:
            r=api.dispatch(other,"/search",{"q":"cybersecurity incident","mode":"vector","ticker":"BBB"})
            self.assertEqual(r["retrieval"]["model"],MODEL)
            self.assertEqual(r["retrieval"]["eligible"],2)
            self.assertFalse(r["retrieval"]["approximate"])
            self.assertEqual(r["items"][0]["id"],"two")
            self.assertNotIn("embedding",r["items"][0])

    def test_replacement_and_update_invalidates_vectors(self):
        sync_vectors(self.db)
        self.save(1,"one","2024-01-01",["replacement revenue"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM passage_vector").fetchone()[0],2)
        r=search(self.db,"cybersecurity incident",mode="vector",ticker="AAA")
        self.assertEqual(r["total"],0)
        self.assertTrue(r["retrieval"]["approximate"])
        sync_vectors(self.db)
        with self.db:
            self.db.execute("UPDATE passage SET body='tariffs revised' WHERE filing='one'")
        self.assertEqual(search(self.db,"tariffs")["total"],1)
        self.assertEqual(search(self.db,"tariffs",mode="vector",ticker="AAA")["total"],0)
        self.assertTrue(audit_index(self.db)["ok"])
        sync_vectors(self.db)
        self.assertEqual(search(self.db,"tariffs",mode="vector",ticker="AAA")["items"][0]["id"],"one")

    def test_rank_matches_independent_numpy_oracle(self):
        sync_vectors(self.db)
        q=encode("cybersecurity incident",np)
        expected=[]
        for r in self.db.execute("SELECT p.id,v.embedding,c.ticker FROM passage p JOIN passage_vector v ON v.passage_id=p.id JOIN filing f ON f.id=p.filing JOIN company c ON f.cik=c.cik"):
            score=float(np.frombuffer(r["embedding"],dtype="<f4")@q)
            if score>0:
                expected.append((score,r["id"],r["ticker"]))
        expected.sort(key=lambda x:(-x[0],x[1],x[2]))
        r=search(self.db,"cybersecurity incident",mode="vector",limit=1)
        self.assertEqual(r["total"],len(expected))
        self.assertEqual(r["items"][0]["passage_id"],expected[0][1])
        r=search(self.db,"cybersecurity incident",mode="vector",limit=1,offset=1)
        self.assertEqual(r["items"][0]["passage_id"],expected[1][1])
        with self.assertRaises(ValueError):
            search(self.db,"x",mode="vector",offset=10000)

    def test_ranked_or_retrieval_keeps_strict_lexical_contract(self):
        self.assertEqual(search(self.db,"cybersecurity revenue")["total"],0)
        r=api.dispatch(self.db,"/search",{"q":"cybersecurity revenue","mode":"ranked","ticker":"AAA"})
        self.assertEqual(r["total"],1)
        self.assertEqual(r["items"][0]["id"],"one")
        with self.assertRaises(ValueError):
            search(self.db,'"cybersecurity revenue"',mode="ranked")

    def test_snapshot_preserves_observed_vintage(self):
        demo(self.db)
        before=statements(self.db,320193)
        sync_vectors(self.db)
        dest=Path(self.tmp.name)/"vintage"
        manifest=create_snapshot(self.db,dest)
        self.assertEqual(verify_snapshot(dest),manifest)
        with self.db:
            self.db.execute("UPDATE fact SET val='123' WHERE cik=320193 AND metric='revenue'")
        self.save(1,"one","2026-01-01",["new revision only"])
        self.assertNotEqual(statements(self.db,320193),before)
        with contextlib.closing(connect(dest/DB_NAME,readonly=True)) as frozen:
            self.assertEqual(statements(frozen,320193),before)
            self.assertEqual(search(frozen,"revision only",ticker="AAA")["total"],0)
            with self.assertRaises(sqlite3.OperationalError):
                frozen.execute("DELETE FROM fact")
        with self.assertRaises(FileExistsError):
            create_snapshot(self.db,dest)
        with (dest/DB_NAME).open("ab") as f:
            f.write(b"tamper")
        with self.assertRaisesRegex(ValueError,"checksum"):
            verify_snapshot(dest)

    def test_compaction_preserves_results_and_rejects_open_transaction(self):
        sync_vectors(self.db)
        before=search(self.db,"cybersecurity",mode="vector")
        result=compact_index(self.db,merge_pages=16,vacuum_pages=16)
        self.assertTrue(result["vacuum_supported"])
        self.assertTrue(audit_index(self.db)["ok"])
        self.assertEqual(search(self.db,"cybersecurity",mode="vector"),before)
        self.db.execute("BEGIN")
        with self.assertRaises(ValueError):
            compact_index(self.db)
        with self.assertRaises(ValueError):
            sync_vectors(self.db)
        with self.assertRaises(ValueError):
            create_snapshot(self.db,Path(self.tmp.name)/"busy")
        self.db.rollback()

    def test_cli_snapshot_and_vector_mode(self):
        dest=Path(self.tmp.name)/"cli-snapshot"
        with patch.dict(os.environ,EDGAR_DB=str(self.path)):
            for args in (["vector-sync","--max-passages","2"],["snapshot-create",str(dest)],
                         ["snapshot-verify",str(dest)],["--snapshot",str(dest),"search","cybersecurity","--mode","vector"],
                         ["compact-index","--merge-pages","16","--vacuum-pages","0"]):
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    cli.main(args)
                self.assertIsInstance(json.loads(out.getvalue()),dict)
            with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                cli.main(["--snapshot",str(dest),"demo"])

    def test_v1_migration_preserves_passages_and_legacy_vacuum_policy(self):
        old=Path(self.tmp.name)/"old.db"
        with contextlib.closing(sqlite3.connect(old)) as db:
            db.executescript((ROOT/"001.sql").read_text())
            with db:
                db.execute("INSERT INTO company(ticker,cik,name) VALUES('OLD',9,'Legacy')")
                db.execute("INSERT INTO filing(id,cik,form,filed,url,digest,sample) VALUES('old',9,'10-K','2024-01-01','url','digest',0)")
                db.execute("INSERT INTO passage(filing,section,body) VALUES('old','Risk','legacy tariff')")
        with contextlib.closing(connect(old)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],2)
            self.assertEqual(search(db,"tariff")["total"],1)
            self.assertTrue(sync_vectors(db)["complete"])
            self.assertFalse(compact_index(db)["vacuum_supported"])
            self.assertTrue(audit_index(db)["ok"])
