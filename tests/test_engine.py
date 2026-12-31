import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlsplit

from edgardb import EdgarDB, api, cli
from edgardb.finance import statements, normalize
from edgardb.research import search, compare, align
from edgardb.sec import demo, ingest, Client
from edgardb.store import connect, save, parse, ALLOWED

APPLE = "0000320193-24-000123"
NEXT = "0000320193-25-000079"
HTML = """<html><head><title>Skip</title></head><body><ix:header>secret</ix:header>
<div style="display: none">hidden</div><h2>Item 1A. Risk Factors</h2>
<p>Supply <span>chain</span> issues &amp; costs.</p><script>alert(1)</script>
<div>Item 7. Management’s discussion</div><p>Revenue grew.</p></body></html>"""


class Database(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, EDGAR_DB=tmp.name+"/test.db")
        env.start()
        self.addCleanup(env.stop)
        self.db = connect()
        self.addCleanup(self.db.close)
        demo(self.db)

    def query(self, path, **p):
        return api.dispatch(self.db, path, p)

    def test_migration(self):
        with contextlib.closing(connect()) as db:
            self.assertEqual(db.execute("pragma user_version").fetchone()[0], 2)
            self.assertEqual(db.execute("pragma integrity_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("pragma foreign_key_check").fetchall(), [])

    def test_idempotency_and_atomicity(self):
        demo(self.db)
        self.assertEqual(self.query("/health")["filings"], 11)
        args = (self.db, 320193, APPLE, "10-K", "2024-11-01", "2024-09-28", "url")
        with self.assertRaises(Exception):
            save(*args, [("Risk factors", None)])
        self.assertEqual(search(self.db, "supply")["total"], 2)
        self.assertTrue(save(*args, [("Test", "new passage")]))
        self.assertFalse(save(*args, [("Test", "new passage")]))
        demo(self.db)
        self.assertEqual(search(self.db, "supply")["total"], 1)

    def test_parse(self):
        rows = parse(HTML, "10-K")
        self.assertEqual(rows[1], ("Risk factors", "Supply chain issues & costs."))
        self.assertEqual(rows[-1], ("Management discussion", "Revenue grew."))
        self.assertEqual(len(rows), 4)
        self.assertEqual(parse("<p>Item 2.</p>", "10-Q")[0][0], "Management discussion")
        self.assertIn("II", parse("<p>Part II</p><p>Item 2.</p>", "10-Q")[-1][0])
        with self.assertRaises(ValueError):
            parse("<script>bad()</script>", "8-K")

    def test_phrase_filters(self):
        out = self.query("/search", q='"supply chain"', form="10-K", company="apple", ticker="aapl",
                         section="risk", start="2024-01-01", end="2024-12-31")
        self.assertEqual(out["total"], 1)
        self.assertEqual(out["items"][0]["id"], APPLE)
        self.assertTrue(out["items"][0]["highlights"])
        self.assertEqual(search(self.db, '"chain supply"')["total"], 0)
        self.assertEqual(search(self.db, "chain supply")["total"], 2)
        self.assertEqual(search(self.db, "' OR 1=1 --")["total"], 0)
        self.assertEqual(search(self.db, "intelligence", offset=6, limit=2)["total"], 7)

    def test_rank(self):
        save(self.db, 320193, "a", "8-K", "2026-01-01", "", "url", [("Body", "margin margin margin"), ("Body", "margin revenue risk")])
        hits = search(self.db, "margin")["items"]
        self.assertGreater(hits[0]["score"], hits[1]["score"])

    def test_semantic(self):
        for mode in ["semantic", "hybrid"]:
            self.assertEqual(search(self.db, "robotics", mode=mode)["items"][0]["ticker"], "TSLA")
            self.assertEqual(search(self.db, "unknownxyz", mode=mode)["total"], 0)
        with self.assertRaises(ValueError):
            search(self.db, '"supply"', mode="hybrid")

    def test_calculations(self):
        new, old = statements(self.db, 320193)
        v = new["values"]
        self.assertEqual(v["free_cash_flow"], 98767000000)
        self.assertAlmostEqual(v["roe"], 112010/((73733+56950)/2))
        self.assertAlmostEqual(v["revenue_growth"], 416161/391035-1)
        self.assertAlmostEqual(v["gross_margin"], 195201/416161)
        self.assertAlmostEqual(v["fcf_margin"], 98767/416161)
        self.assertIsNone(old["values"]["roe"])
        self.assertIsNone(statements(self.db, 789019)[0]["values"]["capex"])
        self.assertEqual(len(new["sources"]["revenue_growth"]), 2)
        self.assertEqual(len(statements(self.db, 320193, as_of="2025-01-01")), 1)
        self.assertIsNone(statements(self.db, 320193, currency="EUR")[0]["values"]["revenue"])

    def test_quarters_and_amendment(self):
        rows = []
        for n, (end, value) in enumerate([("2024-03-31", 10), ("2024-06-30", 35), ("2024-09-30", 44), ("2024-12-31", 60)]):
            form = "10-K" if n == 3 else "10-Q"
            save(self.db, 15, str(n), form, end, end, "url", [("Body", "x")])
            rows.append(dict(start="2024-01-01", end=end, val=value, accn=str(n), filed=end, form=form))
        rows.append(dict(rows[-1], val=65, accn="restated", form="10-K/A", filed="2025-03-01"))
        tags = {"ifrs-full":{"Revenue":{"units":{"EUR":rows}}, "DilutedEarningsLossPerShare":{"units":{"EUR/shares":rows}}}}
        tags["ifrs-full"]["Assets"]={"units":{"EUR":rows}}
        facts = list(normalize(15, {"facts":tags}))
        self.assertEqual(len(facts), 10)
        self.db.executemany("INSERT OR REPLACE INTO fact VALUES(?,?,?,?,?,?,?,?,?,?,?)", facts*2)
        q = statements(self.db, 15, "quarterly", currency="EUR", as_of="2025-02-28")
        self.assertEqual([r["values"]["revenue"] for r in q], [16, 9, 25, 10])
        self.assertIsNone(q[1]["values"]["eps"])
        self.assertEqual(statements(self.db, 15, currency="EUR")[0]["values"]["revenue"], 65)

    def test_compare(self):
        self.assertEqual(list(align(["RISK   Factors."], ["Risk factors"])), [])
        self.assertEqual(list(align([], ["new"]))[0]["kind"], "added")
        self.assertEqual(list(align(["old"], []))[0]["kind"], "removed")
        diff = compare(self.db, APPLE, NEXT)
        self.assertEqual(len(diff["changes"]["Risk factors"]), 1)
        self.assertEqual(diff["financials"][1]["values"]["eps"], 7.46)
        with self.assertRaises(ValueError):
            compare(self.db, APPLE, APPLE)
        with self.assertRaises(LookupError):
            compare(self.db, "unknown", NEXT)
        with self.assertRaises(ValueError):
            compare(self.db, APPLE, self.query("/companies/MSFT/filings")["items"][0]["id"])

    def test_pages(self):
        self.assertEqual(self.query("/companies", q="BRK")["total"], 1)
        self.assertEqual(self.query("/companies/brk.b")["cik"], 1067983)
        self.assertEqual(len(self.query("/filings", form="10-K", limit="3", offset="1")["items"]), 3)
        self.assertEqual(self.query("/filings/"+APPLE)["ticker"], "AAPL")
        self.assertTrue(self.query("/filings/"+APPLE+"/sections")["sections"])
        metrics = self.query("/companies/AAPL/metrics")
        self.assertEqual(metrics["fields"], metrics["ratios"])
        self.assertIn("2025-09-27", self.query("/companies/AAPL/financials", format="csv"))

    def test_http(self):
        for path, query, status in [
            ("/", "", 200), ("/openapi.json", "", 200), ("/bad", "", 404), ("/api/v1/bad", "", 404),
            ("/api/v1/companies/ABC", "", 404), ("/api/v1/search", "", 400),
            ("/api/v1/search", "q=%22", 400), ("/api/v1/search", "q=fees&weight=2", 400),
            ("/api/v1/search", "q=test&mode=fake", 400), ("/api/v1/compare", "a=1", 400),
            ("/api/v1/companies/AAPL/financials", "currency=ZZ", 400),
            ("/api/v1/companies", "limit=-1", 400), ("/api/v1/companies", "test=1", 400),
            ("/api/v1/filings", "start=2024-03-05&end=2023-01-01", 400),
            ("/api/v1/companies/AAPL/financials", "format=csv", 200)]:
            self.assertEqual(api.response(path, query)[0], status, (path, query))
        statuses = []
        for method in ("GET", "POST"):
            api.application(dict(PATH_INFO="/", QUERY_STRING="", REMOTE_ADDR="test", REQUEST_METHOD=method),
                            lambda status, headers:statuses.append(status[:3]))
        self.assertEqual(statuses, ["200", "405"])
        with patch.object(api, "limiter", api.Limit(1)):
            self.assertEqual(api.response("/openapi.json")[0], 200)
            self.assertEqual(api.response("/openapi.json")[0], 429)

    def test_sdk(self):
        def transport(url, timeout):
            u = urlsplit(url)
            status, _, body = api.response(u.path, u.query)
            if status != 200:
                raise HTTPError(url, status, "error", {}, io.BytesIO(body))
            return io.BytesIO(body)
        with patch("edgardb.urlopen", transport):
            db = EdgarDB()
            company = db.company("aapl")
            self.assertEqual(company.financials()[0]["values"]["eps"], 7.46)
            self.assertEqual(db.search("tariffs", form="10-K")["total"], 2)
            self.assertEqual(company.compare("10-K", [2024, 2025]), db.compare(APPLE, NEXT))
            with self.assertRaises(ValueError):
                db.company("bad").financials()
            with self.assertRaises(ValueError):
                company.compare("10-Q", [2024, 2025])

    def test_cli(self):
        for cmd in ["migrate", "demo", "status", "financials MSFT", "search tariffs", "compare AAPL 2024 2025"]:
            with contextlib.redirect_stdout(io.StringIO()) as output:
                cli.main(cmd.split())
            self.assertTrue(json.loads(output.getvalue()))


class Fake:
    def __init__(self):
        self.urls = []
        self.fail = False

    async def json(self, url):
        if url.endswith("company_tickers.json"):
            return {"0":{"ticker":"ABC", "cik_str":42}}
        if "companyfacts" in url:
            return {"facts":{}}
        batch = {"form":["10-Q", "4"], "reportDate":["2024-03-31"], "filingDate":["2024-04-20", "2024-04-21"],
                 "accessionNumber":["123"], "primaryDocument":["abc.htm"]}
        if url.endswith("CIK0000000042-submissions-001.json"):
            return dict(batch, accessionNumber=["122"], filingDate=["2023-04-20", "2023-04-21"])
        return {"name":"ABC", "filings":{"recent":batch, "files":[{"name":"CIK0000000042-submissions-001.json", "filingTo":"2023-05-01", "filingFrom":"2023-01-01"}]}}

    async def get(self, url):
        self.urls.append(url)
        if self.fail:
            raise OSError("failure")
        return HTML


class Pipeline(unittest.IsolatedAsyncioTestCase):
    async def test_resume(self):
        client = Fake()
        with contextlib.closing(connect(":memory:")) as db, contextlib.redirect_stderr(io.StringIO()):
            client.fail = True
            with self.assertRaises(RuntimeError):
                await ingest(db, ["ABC"], client=client)
            self.assertFalse(db.execute("SELECT * FROM checkpoint").fetchall())
            client.fail = False
            await ingest(db, ["ABC"], client=client)
            self.assertEqual(len(client.urls), 4)
            await ingest(db, ["ABC"], client=client)
            self.assertEqual(len(client.urls), 4)
            await ingest(db, ["ABC"], client=client, refresh=True, start="2024-01-01")
            self.assertEqual(len(client.urls), 5)
            self.assertEqual(db.execute("SELECT count(*) FROM filing").fetchone()[0], 2)
            with self.assertRaises(ValueError):
                await ingest(db, ["UNKNOWN"], client=client)
            self.assertTrue(all(f+"/A" in ALLOWED for f in ALLOWED if not f.endswith("/A")))

    async def test_policy(self):
        with patch.dict(os.environ, SEC_USER_AGENT=""):
            with self.assertRaises(ValueError):
                Client()
        with patch.dict(os.environ, SEC_USER_AGENT="Unit test team contact@test.invalid", SEC_RPS="8"):
            c = Client()
            with patch.object(c.opener, "open", side_effect=[OSError(), io.BytesIO(b'{"value": 4}')]), patch("asyncio.sleep") as pause:
                self.assertEqual((await c.json("https://data.sec.gov/test"))["value"], 4)
                self.assertGreaterEqual(pause.await_count, 3)
            with patch.dict(os.environ, SEC_RPS="11"):
                with self.assertRaises(ValueError):
                    Client()
