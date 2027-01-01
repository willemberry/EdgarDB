"""Reproducible offline million-passage ingestion and concurrent query workload."""
import argparse
import json
import platform
import sqlite3
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier

from edgardb.research import search
from edgardb.store import audit_index, connect, save

TOPICS = ("supply chain logistics", "interest rate debt", "cybersecurity incident",
          "artificial intelligence", "operating margin revenue")


def percentile(samples, q):
    ordered = sorted(samples)
    return round(ordered[min(len(ordered)-1, int(q*len(ordered)))], 3)


def run(path, passages, readers, queries):
    with closing(connect(path)) as db:
        with db:
            db.executemany("INSERT INTO company(ticker,cik,name) VALUES(?,?,?)",
                           [(f"SYN{i:03}", i, f"Synthetic issuer {i}") for i in range(100)])
        started = time.perf_counter()
        for start in range(0, passages, 1000):
            i = start // 1000
            rows = [("Risk" if j % 2 else "Management",
                     f"{TOPICS[i % len(TOPICS)]} issuer{i%100} period{i%19} term{j%997}")
                    for j in range(start, min(start+1000, passages))]
            save(db, i % 100, f"synthetic-{i}", "10-K", "2025-01-01", "", "synthetic", rows)
        seconds = time.perf_counter()-started
        check = audit_index(db)
        if not check["ok"] or check["counts"]["passage"] != passages:
            raise RuntimeError("Ingestion verification failed")
        if search(db, "supply chain")["total"] != sum(min(1000, passages-i) for i in range(0, passages, 5000)):
            raise RuntimeError("Exact search count did not reconcile")
    barrier = Barrier(readers+1)
    def reader(worker):
        timings = []
        with closing(connect(path)) as db:
            barrier.wait()
            for j in range(queries):
                ticker = f"SYN{(worker+j)%100:03}"
                topic = TOPICS[(worker+j)%len(TOPICS)]
                start = time.perf_counter()
                result = search(db, topic, ticker=ticker, limit=10)
                timings.append((time.perf_counter()-start)*1000)
                expected = sum(min(1000, passages-i*1000) for i in range((worker+j)%100, (passages+999)//1000, 100))
                if result["total"] != expected or len(result["items"]) != min(10, expected):
                    raise RuntimeError("Reader count/page mismatch")
                if any(row["ticker"] != ticker for row in result["items"]):
                    raise RuntimeError("Reader filter isolation failed")
        return timings
    def writer():
        with closing(connect(path)) as db:
            barrier.wait()
            for i in range(20):
                save(db, 0, f"writer-{i}", "8-K", "2026-01-01", "", "synthetic",
                     [("Body", "unrelated concurrent writer record")]*10)
        return 200
    with ThreadPoolExecutor(max_workers=readers+1) as pool:
        start = time.perf_counter()
        futures = [pool.submit(reader, i) for i in range(readers)]
        w = pool.submit(writer)
        timings = [x for f in futures for x in f.result()]
        added = w.result()
        elapsed = time.perf_counter()-start
    with closing(connect(path)) as db:
        after = audit_index(db)
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    if not after["ok"] or after["counts"]["passage"] != passages+added:
        raise RuntimeError("Post-stress integrity check failed")
    return dict(dataset="deterministic synthetic disclosures; 100 issuers, 1000 passages per filing",
      python=platform.python_version(), sqlite=sqlite3.sqlite_version, platform=platform.platform(),
      ingestion=dict(passages=passages, filings=check["counts"]["filing"], seconds=round(seconds,3),
        passages_per_second=round(passages/seconds,2), verified=check["ok"]),
      concurrency=dict(readers=readers, writers=1, read_queries=len(timings), writer_passages=added,
        elapsed_seconds=round(elapsed,3), queries_per_second=round(len(timings)/elapsed,2),
        p50_ms=percentile(timings,.5), p95_ms=percentile(timings,.95), p99_ms=percentile(timings,.99),
        errors=0, post_stress_integrity=after["ok"]),
      final_db_bytes=Path(path).stat().st_size)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--passages", type=int, default=1000000)
    p.add_argument("--readers", type=int, default=8)
    p.add_argument("--queries", type=int, default=10)
    a=p.parse_args()
    if not 1 <= a.passages <= 10_000_000 or not 1 <= a.readers <= 32 or a.queries < 1:
        p.error("Invalid workload configuration")
    with tempfile.TemporaryDirectory() as root:
        print(json.dumps(run(str(Path(root)/"index.db"),a.passages,a.readers,a.queries),indent=2))


if __name__ == "__main__":
    main()
