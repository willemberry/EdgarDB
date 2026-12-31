"""Scale-bound, numerical and snapshot regression tests (entirely offline)."""
import contextlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from edgardb import research
from edgardb.store import connect, save


def add_company(db, ticker, cik):
    with db:
        db.execute("INSERT INTO company(ticker,cik,name) VALUES(?,?,?)", (ticker, cik, ticker))


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.db = connect(":memory:")
        self.addCleanup(self.db.close)
        add_company(self.db, "AAA", 1)
        add_company(self.db, "BBB", 2)
        save(self.db, 1, "noise", "10-K", "2024-01-01", "", "url",
             [("Body", f"routine disclosure revenue sector{i}") for i in range(1800)])
        save(self.db, 1, "rare", "10-K", "2025-01-01", "", "url",
             [("Risk", "cybersecurity incident ransomware"),
              ("Risk", "cybersecurity monitoring network"),
              ("Risk", "incident response investigation")])
        save(self.db, 2, "other", "10-K", "2025-01-01", "", "url",
             [("Risk", "cybersecurity incident breach")])

    def test_large_scope_reaches_late_matches(self):
        r = research.search(self.db, "cybersecurity incident", mode="hybrid", ticker="AAA")
        self.assertEqual(r["retrieval"]["scope"], "fts_candidates")
        self.assertTrue(r["retrieval"]["approximate"])
        self.assertEqual(r["retrieval"]["candidates"], 3)
        self.assertEqual(r["items"][0]["id"], "rare")
        self.assertTrue(all(x["ticker"] == "AAA" for x in r["items"]))
        self.assertTrue(all(x["id"] == "rare" for x in r["items"]))

    def test_bounded_pool_and_stable_pages(self):
        args = dict(q="revenue", mode="hybrid", ticker="AAA")
        result = research.search(self.db, **args, limit=10)
        next_page = research.search(self.db, **args, limit=5, offset=5)
        self.assertEqual(result["retrieval"]["candidates"], research.CANDIDATE_LIMIT)
        self.assertLessEqual(result["total"], research.CANDIDATE_LIMIT)
        self.assertEqual([x["passage_id"] for x in result["items"][5:]],
                         [x["passage_id"] for x in next_page["items"]])
        self.assertEqual(result, research.search(self.db, **args, limit=10))
        self.assertEqual(research.search(self.db, "revenue")["total"], 1800)

    def test_filters_and_zero_hits(self):
        r = research.search(self.db, "cybersecurity", mode="semantic", start="2025-01-01", ticker="AAA")
        self.assertEqual(r["retrieval"]["scope"], "full_scope")
        self.assertFalse(r["retrieval"]["approximate"])
        self.assertTrue(r["items"])
        self.assertEqual(research.search(self.db, "unseenxyz", mode="hybrid")["total"], 0)
        self.assertEqual(research.search(self.db, "cybersecurity", mode="hybrid", end="2024-12-31")["total"], 0)

    def test_weight_boundaries(self):
        r = research.search(self.db, "cybersecurity incident", mode="hybrid", weight=1)
        self.assertTrue(r["items"])
        self.assertEqual(r["total"], 2)
        self.assertEqual(research.search(self.db, "cybersecurity", mode="hybrid", weight=0)["items"],
                         [dict(x, score=(1 / (60 + i))) for i, x in enumerate(
                             research.search(self.db, "cybersecurity", mode="semantic")["items"], 1)])

    def test_randomized_projection_quality_and_repeatability(self):
        rng = np.random.default_rng(13)
        matrix = rng.normal(size=(180, 8)) @ rng.normal(size=(8, 140))
        basis = research.right_basis(matrix, 8, np)
        self.assertTrue(np.allclose(basis @ basis.T, np.eye(8), atol=1e-10))
        self.assertLess(np.linalg.norm(matrix - matrix @ basis.T @ basis) / np.linalg.norm(matrix), 1e-10)
        np.testing.assert_allclose(basis, research.right_basis(matrix, 8, np))


class SnapshotTests(unittest.TestCase):
    def test_lexical_count_and_page_share_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
            path = str(Path(tmp) / "index.db")
            reader = stack.enter_context(contextlib.closing(connect(path)))
            writer = stack.enter_context(contextlib.closing(connect(path)))
            add_company(writer, "AAA", 1)
            save(writer, 1, "one", "10-K", "2024-01-01", "", "url", [("Body", "tariffs")])
            fetch = research._fts_rows

            def interleave(*args, **kwargs):
                save(writer, 1, "two", "10-K", "2025-01-01", "", "url", [("Body", "tariffs tariffs")])
                return fetch(*args, **kwargs)

            with patch.object(research, "_fts_rows", side_effect=interleave):
                result = research.search(reader, "tariffs")
            self.assertEqual(result["total"], 1)
            self.assertEqual(len(result["items"]), 1)
            self.assertEqual(research.search(reader, "tariffs")["total"], 2)
            self.assertFalse(reader.in_transaction)

    def test_read_does_not_commit_caller_transaction(self):
        with contextlib.closing(connect(":memory:")) as db:
            db.execute("INSERT INTO company(ticker,cik,name) VALUES('ZZZ',3,'ZZZ')")
            research.search(db, "tariffs")
            self.assertTrue(db.in_transaction)
            db.rollback()
            self.assertEqual(db.execute("SELECT count(*) FROM company").fetchone()[0], 0)
