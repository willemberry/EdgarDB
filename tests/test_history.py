import unittest
from edgardb.history import register,resolve,revisions,archive
from edgardb.store import connect,save


class History(unittest.TestCase):
    def setUp(self):
        self.db=connect(":memory:")
        self.addCleanup(self.db.close)
        for a,form,day in [("a","10-K","2024-02-01"),("b","10-K/A","2024-03-01")]:
            save(self.db,42,a,form,day,"2023-12-31","url",[("Item","cash")])

    def test_intervals(self):
        register(self.db,"XYZ",42,"2024-02-01","2024-03-01","a")
        self.assertEqual(resolve(self.db,"xyz","2024-03-01")["cik"],42)
        with self.assertRaises(LookupError):
            resolve(self.db,"XYZ","2024-03-02")
        with self.assertRaises(ValueError):
            register(self.db,"XYZ",42,"2024-03-01","2025-01-01","b")
        with self.assertRaises(ValueError):
            register(self.db,"XYZ",43,"2025-01-01","2026-01-01","b")

    def test_cutoffs_and_refresh(self):
        for a,day,val in [("a","2024-02-01","10"),("b","2024-03-01","20")]:
            with self.db:
                self.db.execute("DELETE FROM fact")
                self.db.execute("INSERT INTO fact VALUES(42,'cash','Cash','USD','','2023-12-31',?,?,?,'companyfacts',0)",(day,a,val))
                archive(self.db,42)
                archive(self.db,42)
        args=(self.db,42,"cash","2023-12-31")
        self.assertEqual(revisions(*args,"2024-01-01"),[])
        self.assertEqual([x["val"] for x in revisions(*args,"2024-02-29")],["10"])
        rows=revisions(*args,"2024-03-01")
        self.assertEqual(len(rows),2)
        self.assertTrue(rows[1]["changed"] and rows[1]["amendment"])
        self.assertEqual(rows[1]["previous_accession"],"a")


class Identity(unittest.IsolatedAsyncioTestCase):
    async def test_pinned_issuer_and_reassignment(self):
        from test_engine import Fake
        from edgardb.sec import ingest
        class Client(Fake):
            async def json(self,url):
                result=await super().json(url)
                if "submissions" in url:
                    result["cik"]="0000000042"
                return result
        db=connect(":memory:")
        self.addCleanup(db.close)
        with self.assertRaises(ValueError):
            await ingest(db,["ABC"],client=Client(),issuer_cik=43)
        await ingest(db,["ABC"],client=Client(),issuer_cik=42,max_filings=1)
        db.execute("UPDATE company SET cik=43")
        db.commit()
        with self.assertRaises(ValueError):
            await ingest(db,["ABC"],client=Client(),issuer_cik=42)
        self.assertEqual(db.execute("SELECT cik FROM company").fetchone()[0],43)


class RevisionAPI(unittest.TestCase):
    def test_revision_cutoff(self):
        from edgardb.api import dispatch
        db=connect(":memory:")
        self.addCleanup(db.close)
        db.execute("INSERT INTO company(ticker,cik,name) VALUES('XYZ',7,'Example')")
        db.execute("INSERT INTO fact VALUES(7,'cash','Cash','USD','','2023-12-31','2024-03-01','a','1','companyfacts',0)")
        archive(db,7)
        path="/companies/XYZ/revisions"
        with self.assertRaises(ValueError):
            dispatch(db,path,{})
        params=dict(metric="cash",end="2023-12-31",as_of="2024-02-29")
        self.assertEqual(dispatch(db,path,params)["items"],[])
        params["as_of"]="2024-03-01"
        self.assertEqual(dispatch(db,path,params)["items"][0]["accession"],"a")
