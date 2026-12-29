"""Deterministic local measurements, excluding network and SEC availability."""
import json
import math
import os
import platform
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from statistics import mean
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from edgardb.api import response
from edgardb.research import search
from edgardb.sec import demo
from edgardb.store import connect, parse, save

JUDGMENTS = {
    "artificial intelligence":{"MSFT", "NVDA", "AMZN", "META", "JPM", "GS", "TSLA"},
    "interest rate":{"BRK-B"},
    "capital expenditures":{"GOOGL"},
    "supply chain":{"AAPL"},
    "robotics":{"TSLA"},
    "AI":{"MSFT", "NVDA", "AMZN", "META", "JPM", "GS", "TSLA"},
    "computing":{"NVDA", "AMZN"},
    "import restrictions":{"AAPL"},
}
N = 400


def quality(db, mode, k=5):
    samples = []
    for query, gold in JUDGMENTS.items():
        result = search(db, query, limit=100, mode=mode)
        unique = list(dict.fromkeys(r["ticker"] for r in result["items"]))[:k]
        hits = [i for i, t in enumerate(unique, 1) if t in gold]
        dcg = sum(1/math.log2(i+1) for i in hits)
        ideal = sum(1/math.log2(i+1) for i in range(1, min(k, len(gold))+1))
        samples.append([len(hits)/len(gold), 1/hits[0] if hits else 0, dcg/ideal])
    return dict(zip(["recall@5", "mrr@5", "ndcg@5"], [round(mean(col), 4) for col in zip(*samples)]))


def timing(fn, n=100):
    for _ in range(5):
        fn()
    times = []
    for _ in range(n):
        start = perf_counter()
        fn()
        times.append(1000*(perf_counter()-start))
    times.sort()
    return {f"p{k}":round(times[math.ceil(k*n/100)-1], 4) for k in (50, 95, 99)}


def run(folder):
    with closing(connect(":memory:")) as sample:
        demo(sample)
        quality_table = {mode:quality(sample, mode) for mode in ("lexical", "semantic", "hybrid")}
    os.environ["EDGAR_DB"] = str(Path(folder)/"bench.db")
    with closing(connect()) as db:
        db.execute("INSERT INTO company VALUES('TEST',1,'Fixture',NULL,NULL)")
        docs = ["<h2>Item 1A. Risk Factors</h2>"+"".join(
            f"<p>Scenario {i} paragraph {j} considers changes in operating costs, demand and credit conditions. "+
            ("Supply chain disruption may affect operating results." if (i+j)%11 == 0 else "Management reviews forecasts quarterly.")+"</p>"
            for j in range(48)) for i in range(N)]
        start = perf_counter()
        parsed = [parse(s, "10-K") for s in docs]
        parse_rate = N/(perf_counter()-start)
        start = perf_counter()
        for i, rows in enumerate(parsed):
            save(db, 1, str(i), "10-K", "2025-01-01", "2024-12-31", "fixture", rows)
        write_rate = N/(perf_counter()-start)
        def request():
            status, _, body = response("/api/v1/search", "q=supply+chain")
            assert status == 200 and json.loads(body)["total"] > 0
        def lookup():
            return db.execute("SELECT * FROM passage WHERE filing=? ORDER BY id", ("125",)).fetchall()
        pages = db.execute("select sum(pgsize) from dbstat where name like 'corpus_%'").fetchone()[0]
        return dict(platform=platform.system()+" "+platform.machine(), python=platform.python_version(),
                    sqlite=sqlite3.sqlite_version, documents=N, passages=sum(map(len, parsed)),
                    input_bytes=sum(map(len, docs)), fts_bytes=pages, parse_docs_s=round(parse_rate, 2),
                    index_docs_s=round(write_rate, 2), lookup_ms=timing(lookup),
                    lexical_ms=timing(lambda:search(db, "supply chain")), handler_ms=timing(request),
                    sample_quality=quality_table)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        print(json.dumps(run(folder), indent=2))

