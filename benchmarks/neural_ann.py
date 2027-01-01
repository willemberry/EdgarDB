"""Measure ANN approximation against exact MiniLM cosine, not relevance."""
import argparse
import json
import platform
import resource
import tempfile
import time
import zipfile
from contextlib import closing
from pathlib import Path

import numpy as np

from edgardb.neural import Encoder, NeuralIndex, build, MODEL
from edgardb.operations import create_snapshot
from edgardb.store import connect, save


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("--model",type=Path,required=True)
    p.add_argument("--sizes",type=int,nargs="+",default=[500,2000])
    p.add_argument("--queries",type=int,default=40)
    p.add_argument("--raw",type=Path,help="Per-query exact and HNSW measurements")
    a=p.parse_args()
    if not all(20<=n<=100000 for n in a.sizes) or not 1<=a.queries<=200:
        p.error("Invalid benchmark bounds")
    enc=Encoder(a.model)
    results=[]
    records=[]
    with zipfile.ZipFile(a.archive) as z, tempfile.TemporaryDirectory() as root:
        docs=[]
        with z.open("fiqa/corpus.jsonl") as f:
            for raw in f:
                docs.append(json.loads(raw)["text"])
                if len(docs)==max(a.sizes):
                    break
        with z.open("fiqa/queries.jsonl") as f:
            queries=[json.loads(raw)["text"] for _,raw in zip(range(a.queries),f)]
        for n in a.sizes:
            path=Path(root)/str(n)
            path.mkdir()
            with closing(connect(path/"db.sqlite")) as db:
                with db:
                    db.execute("INSERT INTO company(ticker,cik,name) VALUES('FIQA',1,'FiQA')")
                for i in range(0,n,100):
                    save(db,1,f"fiqa-{i}","10-K","2025-01-01","","fixture",
                         [("Answer",text) for text in docs[i:min(i+100,n)]])
                create_snapshot(db,path/"snapshot")
            started=time.perf_counter()
            partial=build(path/"snapshot",path/"neural",enc,max_new=min(32,n-1))
            if partial["complete"] or (path/"neural").exists():
                raise RuntimeError("Incomplete generation was published")
            complete=build(path/"snapshot",path/"neural",enc)
            if not complete["complete"] or complete["new"]+partial["new"]!=n:
                raise RuntimeError("Resume coverage mismatch")
            elapsed=time.perf_counter()-started
            index=NeuralIndex(path/"snapshot",path/"neural",enc)
            def measure(op):
                started=time.perf_counter()
                rows=op()["items"]
                return {r["passage_id"] for r in rows},(time.perf_counter()-started)*1000
            exact=[]; exact_times=[]
            for q in queries:
                ids,ms=measure(lambda:index.rank(q,exact=True));exact.append(ids);exact_times.append(ms)
            settings={}
            for ef in (16,64,128):
                recalls=[]; times=[]
                for number,(q,gold) in enumerate(zip(queries,exact)):
                    ids,ms=measure(lambda:index.rank(q,ef=ef))
                    overlap=len(ids&gold)/len(gold)
                    recalls.append(overlap);times.append(ms)
                    records.append(dict(passages=n,query_number=number,ef_search=ef,ann_recall10=overlap,
                                    exact_ms=exact_times[number],ann_ms=ms))
                settings[str(ef)]=dict(recall_at_10=round(float(np.mean(recalls)),6),
                    p50_ms=round(float(np.percentile(times,50)),3),p95_ms=round(float(np.percentile(times,95)),3),p99_ms=round(float(np.percentile(times,99)),3))
            filtered=index.rank(queries[0],ticker="FIQA")
            assert filtered["algorithm"]=="exact" and filtered["items"]
            assert all(r["ticker"]=="FIQA" for r in filtered["items"])
            results.append(dict(passages=n,queries=len(queries),seconds=round(elapsed,3),resume=dict(partial=partial,new=complete["new"]),
                exact_p50_ms=round(float(np.percentile(exact_times,50)),3),exact_p95_ms=round(float(np.percentile(exact_times,95)),3),exact_p99_ms=round(float(np.percentile(exact_times,99)),3),
                settings=settings,artifact_bytes=sum(p.stat().st_size for p in (path/"neural").iterdir()),
                filtered_exact_verified=True))
            print(f"Completed ANN size {n}",file=__import__("sys").stderr,flush=True)
    if a.raw:
        a.raw.write_text("".join(json.dumps(r,separators=(",",":"))+"\n" for r in records),encoding="utf-8")
    print(json.dumps(dict(dataset="First N FiQA passages and first Q query texts; no relevance judgments used",
        model=MODEL,platform=platform.platform(),python=platform.python_version(),
        peak_rss_platform_units=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        note="End-to-end search includes query encoding and metadata; recall measures ANN overlap with exact cosine, not semantic relevance.",
        measurements=results),indent=2))


if __name__=="__main__":
    main()
