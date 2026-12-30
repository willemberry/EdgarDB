import asyncio
import io
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stderr
from unittest.mock import patch

from edgardb import EdgarDB, api
from edgardb.sec import Client, SEC, ingest
from edgardb.store import connect, save
from edgardb.finance import normalize
from test_engine import Fake


class Validation(unittest.IsolatedAsyncioTestCase):
    async def test_cap_resume_and_concurrency(self):
        class Batch(Fake):
            active = peak = 0

            async def json(self, url):
                if "submissions" not in url:
                    return await super().json(url)
                batch = dict(form=["6-K", "6-K/A"]*3, filingDate=["2025-04-10"]*6,
                             accessionNumber=list("123456"), primaryDocument=["main.htm"]*6)
                return {"name":"Test", "filings":{"recent":batch}}

            async def get(self, url):
                self.active += 1
                self.peak = max(self.peak, self.active)
                await asyncio.sleep(0)
                self.active -= 1
                return await super().get(url)

        client = Batch()
        with closing(connect(":memory:")) as db, redirect_stderr(io.StringIO()):
            with self.assertRaises(ValueError):
                await ingest(db, ["ABC"], client=client, max_filings=0)
            await ingest(db, ["ABC"], client=client, max_filings=4)
            self.assertEqual(client.peak, 4)
            self.assertFalse(db.execute("SELECT * FROM checkpoint").fetchall())
            for _ in range(2):
                await ingest(db, ["ABC"], client=client)
            self.assertEqual(len(client.urls), 6)
            self.assertEqual(api.dispatch(db,"/filings",{"form":"6-K/A"})["total"], 3)

    async def test_metadata_cache(self):
        with patch.dict(os.environ, SEC_USER_AGENT="Tests contact@test.invalid"):
            client = Client()
            with patch.object(client,"get",return_value='{}') as fetch:
                for _ in range(2):
                    await client.json(SEC+"files/company_tickers.json")
                self.assertEqual(fetch.await_count, 1)

    def test_readers_and_provenance(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, EDGAR_DB=folder+"/test.db"), closing(connect()) as db:
            db.execute("INSERT INTO company VALUES ('A',1,'ABC',NULL,NULL)")
            args = (db,1,"1","10-K","2025-04-10","2024-12-31","url",[("Body","hello")])
            save(*args, sample=True)
            self.assertTrue(save(*args))
            with ThreadPoolExecutor(4) as pool:
                for status, _, body in pool.map(lambda _: api.response("/api/v1/search","q=hello"), range(12)):
                    self.assertEqual(status, 200)
                    self.assertEqual(json.loads(body)["items"][0]["sample"], 0)
            for query in ["q=x&q=y","q="+"a"*8192,"q="]:
                self.assertEqual(api.response("/api/v1/search",query)[0],400)
            self.assertEqual(api.response("/api/v1/compare","a=1&b=2&first=2020")[0],400)

    def test_invalid_facts(self):
        data = {"facts":{"us-gaap":{"Assets":{"units":{"USD":[{},dict(form="10-K",val=None)]}}}}}
        self.assertEqual(list(normalize(1,data)),[])

    def test_client_pages(self):
        db = EdgarDB()
        with patch.object(db,"search",side_effect=[dict(items=[1],total=2),dict(items=[2],total=2)]):
            self.assertEqual(list(db.passages("x",limit=1)), [1,2])
        with self.assertRaises(ValueError):
            db.company("a").financials(format="csv")

    def test_schema_matches_documentation(self):
        from pathlib import Path
        schema = Path(__file__).resolve().parents[1]/"docs"/"openapi.json"
        self.assertEqual(json.loads(schema.read_text()),api.openapi())

    def test_asgi(self):
        try:
            from fastapi.testclient import TestClient
            from edgardb.server import app
        except ImportError:
            self.skipTest("Optional FastAPI test client unavailable")
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, EDGAR_DB=folder+"/db"):
            with TestClient(app) as client:
                self.assertEqual(client.get("/api/v1/health").json()["status"],"ok")
                self.assertEqual(client.get("/api/v1/search?q=x&q=y").status_code,400)
                self.assertEqual(client.get("/openapi.json").json(),api.openapi())
