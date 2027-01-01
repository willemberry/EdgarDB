"""Fixed real-corpus lexical latency workload, with exact counts; no network."""
import argparse
import json
import math
import platform
import sqlite3
import time
from contextlib import closing

from edgardb.research import search
from edgardb.store import connect

CASES = [
    ("supply chain", {"form": "10-K"}),
    ("liquidity capital resources", {}),
    ("artificial intelligence", {"ticker": "MSFT"}),
    ("risk factors", {"form": "10-Q"}),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    args = parser.parse_args()
    measurements = []
    with closing(connect(args.database, readonly=True)) as db:
        if db.execute("SELECT 1 FROM filing WHERE sample=1").fetchone():
            raise ValueError("Genuine-only database required")
        counts = dict(filings=db.execute("SELECT count(*) FROM filing").fetchone()[0],
                      passages=db.execute("SELECT count(*) FROM passage").fetchone()[0])
        if not counts["filings"]:
            raise ValueError("No real filings")
        for query, filters in CASES:
            for _ in range(3):
                expected = search(db, query, mode="ranked", limit=20, **filters)
            times = []
            for _ in range(20):
                start = time.perf_counter()
                actual = search(db, query, mode="ranked", limit=20, **filters)
                times.append((time.perf_counter() - start) * 1000)
                if actual != expected:
                    raise RuntimeError("Non-repeatable query: pause ingestion or use a snapshot")
            ordered = sorted(times)
            measurements.append(dict(query=query, filters=filters, matches=expected["total"],
                returned=len(expected["items"]), samples_ms=times,
                **{f"p{p}_ms": round(ordered[math.ceil(p/100*len(ordered))-1], 3) for p in (50, 95, 99)}))
    print(json.dumps(dict(dataset="Genuine SEC primary filings, ranked BM25, one warm local reader",
        counts=counts, python=platform.python_version(), sqlite=sqlite3.sqlite_version,
        measurements=measurements, note="Exact match counts, first 20 results, no HTTP transport; 3 warmups and 20 samples/query"), indent=2))


if __name__ == "__main__":
    main()
