import json
import unittest
from edgardb.mcp import handle
from edgardb.sec import demo
from edgardb.store import connect


class Tools(unittest.TestCase):
    def setUp(self):
        self.db=connect(":memory:")
        self.addCleanup(self.db.close)
        demo(self.db)
        self.db.execute("PRAGMA query_only=ON")

    def rpc(self,method,**params):
        return handle(self.db,dict(jsonrpc="2.0",method=method,id=1,params=params))

    def test_session(self):
        self.assertIn("tools",self.rpc("initialize")["result"]["capabilities"])
        self.assertEqual(len(self.rpc("tools/list")["result"]["tools"]),4)
        a,b=[r[0] for r in self.db.execute("SELECT id FROM filing WHERE cik=320193 ORDER BY filed")]
        for name,args in [("search",dict(q="supply chain")),("financials",dict(ticker="AAPL",as_of="2025-12-31")),
                          ("compare",dict(a=a,b=b)),("provenance",dict(accession=b))]:
            data=json.loads(self.rpc("tools/call",name=name,arguments=args)["result"]["content"][0]["text"])
            self.assertTrue(data)
            if name=="financials":
                self.assertEqual(data["items"][0]["sources"]["revenue"][0]["accession"],b)

    def test_reject(self):
        for name,args in [("sql",{}),("search",dict(q="a",path="/tmp")),("provenance",dict(accession="../a")),
                          ("financials",dict(ticker="AAPL",as_of="tomorrow")),("search",dict(q="a"*257))]:
            self.assertIn("error",self.rpc("tools/call",name=name,arguments=args))
