import unittest
from benchmarks.annotate import agreement
from benchmarks.scheduled import Histogram


class Measurements(unittest.TestCase):
    def test_kappa(self):
        self.assertEqual(agreement({"a":0,"b":1},{"a":1,"b":0})["kappa"],-1)
        self.assertIsNone(agreement({"a":0},{"a":0})["kappa"])
        with self.assertRaises(ValueError):
            agreement({"a":0},{"b":0})

    def test_tail(self):
        h=Histogram()
        for _ in range(98):
            h.add(.0011)
        h.add(31)
        h.add(40)
        self.assertEqual(h.report(),dict(count=100,overflow=2,p50_ms=2,p95_ms=2,p99_ms=None))

    def test_checkpoint_remains_partial(self):
        from benchmarks.scheduled import checkpoint
        from pathlib import Path
        import tempfile
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for seconds in (60,120):
                checkpoint(root,100,seconds,seconds*30,4,seconds*30-5,0,45000)
            row=json.loads((root/"partial-100.json").read_text())
            self.assertFalse(row["complete"])
            self.assertEqual(row["elapsed_s"],120)
            self.assertEqual(row["completed_reads"],3595)
            self.assertEqual(len(list(root.iterdir())),1)
