"""Pinned MiniLM relevance on a deterministic FiQA corpus subset.

Corpus sampling precedes qrels inspection. Relevance is conditional on at least
one judged relevant passage remaining in the subset; do not compare these
scores with the full-corpus FiQA experiment. Train topics select fusion weight;
published dev is validation, published test is reported once with frozen settings.
"""
import argparse
import hashlib
import json
import platform
import random
import resource
import time
import zipfile
from contextlib import closing
from pathlib import Path

import numpy as np

from edgardb.neural import Encoder, NeuralIndex, MODEL, build
from edgardb.operations import create_snapshot
from edgardb.research import TOKEN, fuse_rankings, search
from edgardb.store import connect, save
from evaluate_fusion import judgments, measure, pct, summarize

WEIGHTS = (.25, .5, .75, .9)
CORPUS_SEED = 7100
TOPIC_SEED = 7101
EF = 64


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--work", type=Path, required=True, help="New empty work directory")
    p.add_argument("--raw", type=Path, required=True)
    p.add_argument("--size", type=int, default=8000)
    a = p.parse_args()
    if not 500<=a.size<=57638 or a.work.exists():
        p.error("Choose a new work directory and a bounded corpus size")
    a.work.mkdir(parents=True)
    enc=Encoder(a.model)
    with zipfile.ZipFile(a.archive) as z:
        docs=[json.loads(line) for line in z.open("fiqa/corpus.jsonl")]
        docs=sorted(random.Random(CORPUS_SEED).sample(docs,a.size),key=lambda d:d["_id"])
        queries={d["_id"]:d["text"] for d in map(json.loads,z.open("fiqa/queries.jsonl"))}
        ids={}
        with closing(connect(a.work/"data.sqlite")) as db:
            with db:
                db.execute("INSERT INTO company(ticker,cik,name) VALUES('FIQA',1,'FiQA')")
            start=time.perf_counter()
            for i in range(0,len(docs),250):
                batch=docs[i:i+250]
                accession=f"fiqa-{i}"
                save(db,1,accession,"10-K","2021-01-01","","fiqa-fixture",
                     [("Answer",(d.get("title","")+" "+d["text"]).strip()) for d in batch])
                rows=db.execute("SELECT id FROM passage WHERE filing=? ORDER BY id",(accession,))
                ids.update((r[0],d["_id"]) for r,d in zip(rows,batch))
            bm_build=time.perf_counter()-start
            create_snapshot(db,a.work/"snapshot")
        del docs
        start=time.perf_counter()
        build(a.work/"snapshot",a.work/"neural",enc,max_new=32)
        completed=build(a.work/"snapshot",a.work/"neural",enc)
        elapsed=time.perf_counter()-start
        if not completed["complete"]:
            raise RuntimeError("Incomplete embedding/artifact coverage")
        index=NeuralIndex(a.work/"snapshot",a.work/"neural",enc)
        corpus=set(ids.values())
        cohorts={}
        for split in ("train","dev","test"):
            grades=judgments(z,split)
            eligible={q:{d:g for d,g in labels.items() if d in corpus}
                      for q,labels in grades.items() if any(d in corpus and g>0 for d,g in labels.items())}
            chosen=sorted(eligible)
            if split=="train":
                chosen=sorted(random.Random(TOPIC_SEED).sample(chosen,min(80,len(chosen))))
            cohorts[split]=(len(grades),eligible,chosen)
        print("Frozen corpus, model and development cohorts; indexing complete",file=__import__("sys").stderr,flush=True)
        records=[]
        with closing(connect(a.work/"snapshot"/"index.sqlite",readonly=True)) as db:
            def evaluate(qid,grades):
                query=" ".join(TOKEN.findall(queries[qid])[:32])
                rankings={}; timings={}
                for mode,operation in (
                    ("bm25",lambda:search(db,query,mode="ranked",limit=100)),
                    ("exact",lambda:index.rank(query,exact=True,limit=100)),
                    ("hnsw",lambda:index.rank(query,ef=EF,limit=100))):
                    started=time.perf_counter()
                    rankings[mode]=operation()["items"]
                    timings[mode]=(time.perf_counter()-started)*1000
                def docids(rows):
                    return [ids[r["passage_id"]] for r in rows]
                scores={name:measure(docids(rows),docids(rows),grades) for name,rows in rankings.items()}
                exact=docids(rankings["exact"]); approx=docids(rankings["hnsw"])
                overlap={f"recall{k}":len(set(exact[:k]) & set(approx[:k]))/len(exact[:k]) for k in (10,100)}
                return rankings,timings,scores,overlap
            train_rows=[]
            for qid in cohorts["train"][2]:
                ranks,times,scores,overlap=evaluate(qid,cohorts["train"][1][qid])
                for weight in WEIGHTS:
                    ranking=fuse_rankings(ranks["bm25"],ranks["hnsw"],weight)[:100]
                    docs= [ids[r["passage_id"]] for r in ranking]
                    scores[str(weight)]=measure(docs,docs,cohorts["train"][1][qid])
                train_rows.append(scores)
            grid={str(w):summarize([r[str(w)] for r in train_rows]) for w in WEIGHTS}
            chosen=max(WEIGHTS,key=lambda w:(grid[str(w)]["ndcg10"],w))
            print(f"Frozen train-selected BM25 weight {chosen}; efSearch={EF}",file=__import__("sys").stderr,flush=True)
            for split in ("dev","test"):
                for qid in cohorts[split][2]:
                    grades=cohorts[split][1][qid]
                    ranks,timing,scores,overlap=evaluate(qid,grades)
                    started=time.perf_counter()
                    fused=fuse_rankings(ranks["bm25"],ranks["hnsw"],chosen)[:100]
                    fusion_ms=(time.perf_counter()-started)*1000
                    ranking=[ids[r["passage_id"]] for r in fused]
                    scores["fusion"]=measure(ranking,ranking,grades)
                    timing["fusion"]=timing["bm25"]+timing["hnsw"]+fusion_ms
                    records.append(dict(split=split,qid=qid,scores=scores,latency_ms=timing,ann_overlap=overlap))
                print(f"Completed {split}: {len(cohorts[split][2])} topics",file=__import__("sys").stderr,flush=True)
        def report(split):
            rows=[r for r in records if r["split"]==split]
            total,eligible,chosen_ids=cohorts[split]
            return dict(total_topics=total,eligible_topics=len(eligible),evaluated_topics=len(rows),
                methods={m:summarize([r["scores"][m] for r in rows]) for m in ("bm25","exact","hnsw","fusion")},
                latency={m:pct([r["latency_ms"][m] for r in rows]) for m in ("bm25","exact","hnsw","fusion")},
                approximation={k:round(float(np.mean([r["ann_overlap"][k] for r in rows])),6) for k in ("recall10","recall100")})
        with a.raw.open("w") as out:
            for row in records:
                out.write(json.dumps(row,separators=(",",":"))+"\n")
        result=dict(dataset="BEIR FiQA deterministic uniform document subset; conditional relevance",documents=len(ids),
            archive_sha256=hashlib.sha256(a.archive.read_bytes()).hexdigest(),corpus_seed=CORPUS_SEED,topic_seed=TOPIC_SEED,
            model=MODEL,train_topics=len(train_rows),train_grid=grid,frozen_weight=chosen,ef_requested=EF,ef_search=max(EF,100),
            validation=report("dev"),held_out=report("test"),bm25_build_seconds=round(bm_build,3),
            neural_build_seconds=round(elapsed,3),neural_passages_per_second=round(len(ids)/elapsed,3),
            ann_artifact_bytes=sum(p.stat().st_size for p in (a.work/"neural").iterdir()),
            rss_peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,platform=platform.platform(),
            note="Single-query latency includes encoding and metadata, fusion sums the two separate channel times. Not comparable to full-corpus results.")
        print(json.dumps(result,indent=2))


if __name__=="__main__":
    main()
