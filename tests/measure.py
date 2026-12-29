"""Portable executable-line measurement when coverage.py is unavailable."""
import sys
import trace
import unittest
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
tracer = trace.Trace(count=True, trace=False)


def run():
    suite = unittest.defaultTestLoader.discover(str(root/"tests"))
    return unittest.TextTestRunner().run(suite)


result = tracer.runfunc(run)
counts = tracer.results().counts
hits = total = 0
for file in sorted((root/"edgardb").glob("*.py")):
    lines = {i for i in trace._find_executable_linenos(str(file)) if i > 0}
    missing = {i for i in lines if not counts.get((str(file), i))}
    print(file.name, len(lines)-len(missing), len(lines), sorted(missing))
    hits += len(lines)-len(missing)
    total += len(lines)
print(f"{hits}/{total} executable lines = {100*hits/total:.2f}%")
sys.exit(not result.wasSuccessful())
