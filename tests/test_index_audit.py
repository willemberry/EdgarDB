import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from edgardb.cli import main
from edgardb.research import search
from edgardb.store import audit_index, connect, save


class IndexAuditTests(unittest.TestCase):
    def test_detects_missing_postings_even_when_content_row_exists(self):
        with contextlib.closing(connect(":memory:")) as db:
            with db:
                db.execute("INSERT INTO company(ticker,cik,name) VALUES('XYZ',1,'Example')")
            save(db, 1, "first", "10-K", "2025-01-01", "", "url", [("Risk", "cybersecurity")])
            self.assertTrue(audit_index(db)["ok"])
            self.assertFalse(db.in_transaction)
            row = db.execute("SELECT id,section,body FROM passage").fetchone()
            with db:
                db.execute("INSERT INTO corpus(corpus,rowid,section,body) VALUES('delete',?,?,?)", tuple(row))
            self.assertEqual(db.execute("SELECT count(*) FROM corpus").fetchone()[0], 1)
            self.assertEqual(search(db, "cybersecurity")["total"], 0)
            result = audit_index(db)
            self.assertFalse(result["ok"])
            self.assertFalse(result["checks"]["fts"]["ok"])
            self.assertTrue(result["checks"]["sqlite"]["ok"])
            self.assertFalse(db.in_transaction)
            self.assertEqual(search(db, "cybersecurity")["total"], 0)  # no repair

    def test_respects_caller_transaction(self):
        with contextlib.closing(connect(":memory:")) as db:
            db.execute("INSERT INTO company(ticker,cik,name) VALUES('XYZ',1,'Example')")
            self.assertTrue(audit_index(db)["ok"])
            self.assertTrue(db.in_transaction)
            db.rollback()
            self.assertEqual(db.execute("SELECT count(*) FROM company").fetchone()[0], 0)

    def test_cli_json_and_failure_exit(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, EDGAR_DB=directory+"/audit.db"):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                main(["audit-index"])
            self.assertTrue(json.loads(output.getvalue())["ok"])
            with contextlib.closing(connect()) as db:
                with db:
                    db.execute("INSERT INTO company(ticker,cik,name) VALUES('XYZ',1,'Example')")
                save(db, 1, "first", "10-K", "2025-01-01", "", "url", [("Risk", "cybersecurity")])
                row = db.execute("SELECT id,section,body FROM passage").fetchone()
                with db:
                    db.execute("INSERT INTO corpus(corpus,rowid,section,body) VALUES('delete',?,?,?)", tuple(row))
            with contextlib.redirect_stdout(io.StringIO()) as output, self.assertRaises(SystemExit) as raised:
                main(["audit-index"])
            self.assertEqual(raised.exception.code, 1)
            self.assertFalse(json.loads(output.getvalue())["ok"])
