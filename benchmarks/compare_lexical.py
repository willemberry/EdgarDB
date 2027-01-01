"""Compare raw ID retrieval on the 50 historical XOM filings frozen by event log."""
import argparse
import hashlib
import json
import math
import sqlite3
import statistics
import tempfile
import time
from contextlib import closing
from pathlib import Path

import tantivy

QUERIES=["liquidity","debt maturity","capital expenditure","natural gas","operating cash flow",
         "carbon emissions","share repurchases","risk factors","crude oil","2024 revenue"]


def compare(db, folder, accessions):
    rows=[]
    for a in sorted(accessions):
        parts=db.execute("SELECT section,body FROM passage WHERE filing=? ORDER BY id",(a,)).fetchall()
        if not parts:
            raise ValueError("Missing source filing")
        rows.extend(" ".join(part) for part in parts)
    digest=hashlib.sha256(json.dumps(rows).encode()).hexdigest()
    sql=folder/"fts.db"
    start=time.perf_counter()
    with closing(sqlite3.connect(sql)) as conn:
        conn.execute("CREATE VIRTUAL TABLE docs USING fts5(body,tokenize='unicode61 remove_diacritics 2')")
        conn.executemany("INSERT INTO docs(body) VALUES(?)",((r,) for r in rows))
        conn.commit()
        fts_time=time.perf_counter()-start
        dest=folder/"tantivy"
        dest.mkdir()
        start=time.perf_counter()
        b=tantivy.SchemaBuilder()
        b.add_text_field("body",stored=True)
        b.add_unsigned_field("ordinal",stored=True)
        index=tantivy.Index(b.build(),path=str(dest))
        writer=index.writer(num_threads=1)
        for i,r in enumerate(rows):
            doc=tantivy.Document()
            doc.add_text("body",r)
            doc.add_unsigned("ordinal",i)
            writer.add_document(doc)
        writer.commit()
        writer.wait_merging_threads()
        index.reload()
        searcher=index.searcher()
        tv_time=time.perf_counter()-start

        def query(engine,q):
            if engine=="fts":
                return [r[0]-1 for r in conn.execute(
                    "SELECT rowid FROM docs WHERE docs MATCH ? ORDER BY rank LIMIT 100",(" OR ".join(q.split()),))]
            parsed=index.parse_query(" OR ".join(q.split()),["body"])
            return [searcher.doc(address).get_first("ordinal") for _,address in searcher.search(parsed,100).hits]

        timings={"fts":[],"tantivy":[]}
        overlap={}
        for trial in range(21):
            for q in QUERIES:
                results={}
                for engine in (["fts","tantivy"] if trial%2 else ["tantivy","fts"]):
                    start=time.perf_counter()
                    results[engine]=query(engine,q)
                    timings[engine].append(round(1000*(time.perf_counter()-start),4))
                if not trial:
                    overlap[q]=len(set(results["fts"][:10]) & set(results["tantivy"][:10]))
        metrics={}
        for engine,values in timings.items():
            warm=values[len(QUERIES):]
            metrics[engine]=dict(qps=1000/statistics.mean(warm),
                **{f"p{p}_ms":sorted(warm)[math.ceil(p*len(warm)/100)-1] for p in (50,95,99)})
        return dict(accessions=sorted(accessions),sha256=digest,passages=len(rows),queries=QUERIES,
            sqlite=sqlite3.sqlite_version,tantivy=tantivy.__version__,build_s=dict(fts=fts_time,tantivy=tv_time),
            bytes=dict(fts=sql.stat().st_size,tantivy=sum(f.stat().st_size for f in dest.iterdir() if f.is_file())),
            warm=metrics,common_top10=overlap,times_ms=timings)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("db",type=Path)
    parser.add_argument("events",type=Path)
    args=parser.parse_args()
    events=[json.loads(line) for line in args.events.read_text().splitlines()]
    ids=[e["accession"] for e in events if e["event"]=="filing" and e["ticker"]=="XOM"][:50]
    if len(set(ids))!=50:
        parser.error("Need 50 distinct XOM filings")
    with tempfile.TemporaryDirectory() as d, closing(sqlite3.connect(args.db.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        print(json.dumps(compare(db,Path(d),ids),indent=2))
