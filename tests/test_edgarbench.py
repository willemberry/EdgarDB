import json
import unittest
from pathlib import Path
from benchmarks.edgarbench import evaluate


class Pilot(unittest.TestCase):
    def test_reproduce(self):
        report=evaluate()
        self.assertFalse(report["independent"])
        self.assertEqual(report,json.loads(Path("research/pilot.json").read_text()))
        self.assertEqual({r["split"] for r in report["rows"]},{"dev","validation","test"})
