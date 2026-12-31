"""Offline two-stage retrieval benchmark; no SEC downloads or sample excerpts."""
import argparse
import json
import platform
import random
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path

from edgardb.research import CANDIDATE_LIMIT, search
from edgardb.store import connect, save

TOPICS = (
    "supply chain shipping supplier inventory logistics",
    "artificial intelligence model inference accelerator software",
    "interest rate credit liquidity debt refinancing",
    "cybersecurity incident ransomware network remediation",
    "revenue operating margins costs market",
)


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(fraction * len(ordered)))]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--passages", type=int, default=60000)
    p.add_argument("--samples", type=int, default=15)
    args = p.parse_args(argv)
    if args.passages < 100 or args.samples < 1:
        p.error("Require at least 100 passages and one sample")
    rng = random.Random(17)
    with tempfile.TemporaryDirectory() as directory, closing(connect(str(Path(directory) / "index.db"))) as db:
        before = time.perf_counter()
        with db:
            db.executemany("INSERT INTO company(ticker,cik,name) VALUES(?,?,?)",
                           [(f"SYN{i:02}", i, f"Synthetic issuer {i}") for i in range(20)])
        for start in range(0, args.passages, 300):
            i = start // 300
            topic = TOPICS[i % len(TOPICS)]
            rows = [("Risk" if j % 3 == 0 else "Management",
                     f"{topic} " + " ".join(f"term{rng.randrange(512)}" for _ in range(24)))
                    for j in range(start, min(start+300, args.passages))]
            save(db, i % 20, f"synthetic-{i}", "10-K", "2025-01-01", "", "synthetic", rows)
        build = time.perf_counter() - before
        result = dict(dataset="seeded synthetic topic passages, seed 17, 20 issuers",
                      passages=db.execute("SELECT count(*) FROM passage").fetchone()[0],
                      filings=db.execute("SELECT count(*) FROM filing").fetchone()[0],
                      python=platform.python_version(), sqlite=sqlite3.sqlite_version,
                      platform=platform.platform(), index_seconds=round(build, 3),
                      candidate_limit=CANDIDATE_LIMIT, samples=args.samples, queries=[])
        for query in ("supply chain", "artificial intelligence", "cybersecurity incident"):
            for mode in ("lexical", "hybrid"):
                search(db, query, mode=mode)
                timings = []
                for _ in range(args.samples):
                    start = time.perf_counter()
                    found = search(db, query, mode=mode)
                    timings.append((time.perf_counter() - start)*1000)
                result["queries"].append(dict(query=query, mode=mode, returned=len(found["items"]),
                    total=found["total"], retrieval=found.get("retrieval"),
                    p50_ms=round(percentile(timings, .5), 3), p95_ms=round(percentile(timings, .95), 3)))
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
