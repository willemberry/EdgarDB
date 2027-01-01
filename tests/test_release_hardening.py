"""Adversarial regression, concurrent read consistency, and real process exits."""
import contextlib
import io
import json
import random
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from edgardb import api
from edgardb.admission import ReadAdmission
from edgardb.finance import normalize, statements
from edgardb.operations import compact_index, create_snapshot, verify_snapshot
from edgardb.research import align, compare, fuse_rankings, search, sections
from edgardb.sec import AccessDenied, Client, SECRedirect, sec_url, retry_delay, ingest
from edgardb.store import audit_index, connect, save
from test_engine import Fake


class AdmissionTests(unittest.TestCase):
    def test_fifo_timeout_queue_and_release(self):
        gate=ReadAdmission(1,2)
        self.assertTrue(gate.acquire())
        order=[]
        def worker(n):
            with gate.slot(timeout=2) as granted:
                if granted:
                    order.append(n)
        threads=[]
        for n in range(2):
            thread=threading.Thread(target=worker,args=(n,))
            thread.start(); threads.append(thread)
            deadline=time.monotonic()+1
            while len(gate.waiters)<n+1 and time.monotonic()<deadline:
                time.sleep(.001)
            self.assertEqual(len(gate.waiters),n+1)
        self.assertFalse(gate.acquire(.01))
        gate.release()
        for thread in threads:
            thread.join(2)
        self.assertEqual(order,[0,1])
        with gate.slot() as granted:
            self.assertTrue(granted)
            self.assertFalse(gate.acquire(.001))
        self.assertTrue(gate.acquire())
        gate.release()
        with self.assertRaises(ValueError):
            ReadAdmission(0)

    def test_api_admission_rejection(self):
        gate=ReadAdmission(1,0)
        gate.acquire()
        with patch.object(api,"admission",gate):
            status,_,body=api.response("/api/v1/health",ip="gate-test")
            self.assertEqual(status,429)
            self.assertIn(b"capacity",body)
        gate.release()
        self.assertEqual(api.response("/api/v1/"+"x"*1025,ip="gate-test")[0],400)


class SECPolicyTests(unittest.IsolatedAsyncioTestCase):
    async def test_access_denial_stops_all_later_requests(self):
        with patch.dict(os.environ, SEC_USER_AGENT="Tests contact@test.invalid",SEC_RPS="3"):
            client=Client()
        error=HTTPError("https://data.sec.gov/test",403,"denied",{},None)
        with patch.object(client.opener,"open",side_effect=error) as request:
            with self.assertRaises(AccessDenied):
                await client.get("https://data.sec.gov/test")
            with self.assertRaises(AccessDenied):
                await client.get("https://www.sec.gov/test")
            self.assertEqual(request.call_count,1)

    async def test_429_retry_exhaustion_stops(self):
        with patch.dict(os.environ, SEC_USER_AGENT="Tests contact@test.invalid"):
            client=Client()
        error=HTTPError("https://data.sec.gov/test",429,"rate limit",{"Retry-After":"2"},None)
        with patch.object(client.opener,"open",side_effect=error), patch("asyncio.sleep") as sleep:
            with self.assertRaises(AccessDenied):
                await client.get("https://data.sec.gov/test")
            self.assertEqual(client.requests,5)
            self.assertEqual(client.retries,4)
            self.assertTrue(any(c.args[0]>=2 for c in sleep.call_args_list))

    async def test_long_retry_after_and_access_protection_page(self):
        with patch.dict(os.environ, SEC_USER_AGENT="Tests contact@test.invalid"):
            client=Client()
        error=HTTPError("https://data.sec.gov/test",429,"rate limit",{"Retry-After":"3600"},None)
        with patch.object(client.opener,"open",side_effect=error):
            with self.assertRaisesRegex(AccessDenied,"retry interval"):
                await client.get("https://data.sec.gov/test")
            self.assertEqual(client.requests,1)
        with patch.dict(os.environ, SEC_USER_AGENT="Tests contact@test.invalid"):
            client=Client()
        with patch.object(client.opener,"open",return_value=io.BytesIO(b"Request Rate Threshold Exceeded")):
            with self.assertRaises(AccessDenied):
                await client.get("https://www.sec.gov/test")
            self.assertTrue(client.denied)
        class Oversize:
            def __len__(self): return 100_000_001
        from unittest.mock import MagicMock
        response=MagicMock()
        response.__enter__.return_value.read.return_value=Oversize()
        with patch.object(client.opener,"open",return_value=response):
            with self.assertRaisesRegex(ValueError,"100 MB"):
                client.read("https://www.sec.gov/test")
        self.assertEqual(retry_delay("invalid"),0)
        self.assertEqual(retry_delay("1"),1)
        self.assertEqual(retry_delay("Wed, 01 Jan 2020 00:00:00 GMT"),0)

    async def test_ingestion_conflict_and_invalid_document(self):
        class Batch(Fake):
            async def json(self,url):
                if "submissions" not in url:
                    return await super().json(url)
                return {"name":"ABC","filings":{"recent":{
                    "form":["10-K","10-K","10-K","10-K"],
                    "filingDate":["2024-03-01","2024-03-01","bad","2024-03-01"],
                    "accessionNumber":["123","123","124","125"],
                    "primaryDocument":["main.htm","main.htm","main.htm","../secret"]}}}
        with contextlib.closing(connect(":memory:")) as db:
            db.execute("INSERT INTO company(ticker,cik,name) VALUES('OTHER',99,'Other')")
            save(db,99,"123","10-K","2024-03-01","2023-12-31","url",[("Risk","old")])
            client=Batch()
            with self.assertRaises(RuntimeError) as exc:
                await ingest(db,["ABC"],client=client)
            self.assertIn("conflicting issuer",str(exc.exception))
            self.assertIn("malformed submission",str(exc.exception))
            self.assertEqual(client.urls,[])
            self.assertEqual(db.execute("SELECT cik FROM filing WHERE id='123'").fetchone()[0],99)
            with self.assertRaises(ValueError):
                await ingest(db,["ABC"],client=client,forms={"bad"})

    def test_redirect_allowlist(self):
        from urllib.request import Request
        self.assertEqual(sec_url("https://data.sec.gov/test"),"https://data.sec.gov/test")
        for url in ("http://www.sec.gov/test","https://www.sec.gov.evil.test/","https://data.sec.gov@evil.test/",
                    "file:///tmp/secret","https://evil.test/"):
            with self.assertRaises(ValueError):
                sec_url(url)
            with self.assertRaises(ValueError):
                SECRedirect().redirect_request(Request("https://www.sec.gov/a"),None,302,"Found",{},url)


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.path=self.root/"db.sqlite"
        self.db=connect(self.path)
        self.addCleanup(self.db.close)
        self.db.execute("INSERT INTO company(ticker,cik,name) VALUES('AAA',1,'Alpha')")
        save(self.db,1,"original","10-K","2024-03-01","2023-12-31","url",[("Risk","debt old")])

    def test_readonly_and_unsupported_schema(self):
        with contextlib.closing(connect(self.path,readonly=True)) as reader:
            self.assertEqual(reader.execute("PRAGMA query_only").fetchone()[0],1)
            with self.assertRaises(sqlite3.OperationalError):
                reader.execute("DELETE FROM filing")
        other=self.root/"unknown.sqlite"
        with contextlib.closing(sqlite3.connect(other)) as db:
            db.execute("PRAGMA user_version=999")
        for readonly in (True,False):
            with self.assertRaises(RuntimeError):
                connect(other,readonly=readonly)

    def test_malformed_observations_filtered(self):
        valid=dict(form="10-K",filed="2024-03-01",end="2023-12-31",accn="original",val=10)
        rows=[valid,dict(valid,end="bad"),dict(valid,accn="../secret"),dict(valid,accn=123),
              dict(valid,end="2025-01-01"),dict(valid,val=float("inf")),dict(valid,val=10**40),
              dict(valid,filed="20240301")]
        data={"facts":{"us-gaap":{"Assets":{"units":{"USD":rows}}}}}
        self.assertEqual(len(list(normalize(1,data))),1)
        with self.assertRaises(ValueError):
            statements(self.db,1,period="unknown")
        with self.assertRaises(ValueError):
            statements(self.db,1,years=0)

    def test_financial_reads_are_snapshot_consistent(self):
        with self.db:
            self.db.execute("INSERT INTO fact VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                            (1,"assets","us-gaap:Assets","USD","","2023-12-31","2024-03-01","original","10","companyfacts",0))
        changed=[]
        def trace(sql):
            if "SELECT * FROM fact" in sql and not changed:
                with contextlib.closing(connect(self.path)) as writer, writer:
                    writer.execute("UPDATE fact SET val='20'")
                changed.append(True)
        self.db.set_trace_callback(trace)
        try:
            self.assertEqual(statements(self.db,1)[0]["values"]["assets"],10)
        finally:
            self.db.set_trace_callback(None)
        self.assertTrue(changed)
        self.assertEqual(statements(self.db,1)[0]["values"]["assets"],20)

    def test_legacy_future_observation_is_not_served(self):
        # An actual older Company Facts row had end after filed; keep the raw
        # database intact, but never let a legacy row enter financial output.
        with self.db:
            self.db.execute("INSERT INTO fact VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (1,"cash","us-gaap:CashAndCashEquivalentsAtCarryingValue","USD","",
                 "2023-12-31","2023-03-27","0001193125-12-134679","100","companyfacts",0))
        self.assertIsNone(statements(self.db,1)[0]["values"]["cash"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM fact").fetchone()[0],1)

    def test_interactive_budgets(self):
        with patch("edgardb.research.MAX_FILING_CHARS",1):
            with self.assertRaisesRegex(ValueError,"budget"):
                sections(self.db,"original")
        with self.assertRaisesRegex(ValueError,"passage alignment"):
            list(align(["a","b"],["c","d"],budget=[3,100]))
        with self.assertRaisesRegex(ValueError,"word alignment"):
            list(align(["one two"],["three four"],budget=[100,3]))
        for params in (dict(limit=0),dict(offset=-1),dict(limit=101)):
            with self.assertRaises(ValueError):
                search(self.db,"debt",**params)
        save(self.db,1,"other","10-K","2025-03-01","2024-12-31","url",[("Risk","debt new")])
        with patch("edgardb.research.MAX_ALIGNMENT_PAIRS",0):
            with self.assertRaises(ValueError):
                compare(self.db,"original","other")

    def child(self, script, *args):
        result=subprocess.run([sys.executable,"-c",script,str(self.path),*map(str,args)],
                              capture_output=True,timeout=30)
        self.assertEqual(result.returncode,23,result.stderr.decode())

    def test_snapshot_manifest_count_schema_and_journal_integrity(self):
        dest=self.root/"snapshot"
        manifest=create_snapshot(self.db,dest)
        file=dest/"manifest.json"
        file.write_text(json.dumps(dict(manifest,schema=999)))
        with self.assertRaisesRegex(ValueError,"format/schema"):
            verify_snapshot(dest)
        file.write_text(json.dumps(dict(manifest,counts=dict(manifest["counts"],passage=999))))
        with self.assertRaisesRegex(ValueError,"count mismatch"):
            verify_snapshot(dest)
        file.write_text(json.dumps(manifest))
        journal=dest/"index.sqlite-wal"
        journal.touch()
        with self.assertRaisesRegex(ValueError,"journal"):
            verify_snapshot(dest)
        journal.unlink()
        with self.assertRaises(ValueError):
            compact_index(self.db,merge_pages=0)
        self.db.execute("BEGIN")
        try:
            with self.assertRaises(ValueError):
                compact_index(self.db)
        finally:
            self.db.rollback()

    def test_seeded_rank_fusion_invariants(self):
        rng=random.Random(17)
        for _ in range(32):
            lex=rng.sample(range(20),10)
            dense=rng.sample(range(20),10)
            def asrows(ids):
                return [dict(passage_id=i,ticker="AAA",excerpt=str(i)) for i in ids]
            rows=fuse_rankings(asrows(lex),asrows(dense),.6)
            self.assertEqual({r["passage_id"] for r in rows},set(lex)|set(dense))
            self.assertEqual(len(rows),len(set(lex)|set(dense)))
            expected=sorted(set(lex)|set(dense),key=lambda i:(-(.6/(61+lex.index(i)) if i in lex else 0)-(.4/(61+dense.index(i)) if i in dense else 0),i))
            self.assertEqual([r["passage_id"] for r in rows],expected)

    def test_abrupt_filing_write_rolls_back(self):
        self.child("""import os,sys
from edgardb.store import connect
db=connect(sys.argv[1])
db.execute('BEGIN IMMEDIATE')
db.execute("DELETE FROM filing WHERE id='original'")
os._exit(23)
""")
        self.assertEqual(search(self.db,"debt")["total"],1)
        self.assertTrue(audit_index(self.db)["ok"])

    def test_abrupt_compaction_transaction_rolls_back(self):
        self.child("""import os,sys
from edgardb.store import connect
db=connect(sys.argv[1])
db.execute('BEGIN IMMEDIATE')
db.execute("INSERT INTO corpus(corpus,rank) VALUES('merge',16)")
os._exit(23)
""")
        self.assertTrue(audit_index(self.db)["ok"])
        self.assertEqual(search(self.db,"debt")["total"],1)

    def test_abrupt_snapshot_never_publishes_incomplete_destination(self):
        dest=self.root/"snapshot"
        self.child("""import os,sys
from edgardb.store import connect
from edgardb import operations
operations.sha256_file=lambda path:os._exit(23)
operations.create_snapshot(connect(sys.argv[1]),sys.argv[2])
""",dest)
        self.assertFalse(dest.exists())
        self.assertEqual(create_snapshot(self.db,dest),verify_snapshot(dest))


if __name__=="__main__":
    unittest.main()
