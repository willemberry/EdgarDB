"""Evaluate frozen fusion on BEIR FiQA: development selection, untouched test, all test."""
import argparse
import csv
import hashlib
import io
import json
import math
import platform
import random
import resource
import sqlite3
import tempfile
import time
import zipfile
from collections import defaultdict
from contextlib import closing
from pathlib import Path

import numpy as np

from edgardb.research import TOKEN, fuse_rankings, search
from edgardb.store import connect, save
from edgardb.vectors import sync_vectors

POOLS = (50, 100)
WEIGHTS = (.75, .9, .97)
METRICS = ("ndcg5", "ndcg10", "ndcg20", "recall10", "recall50", "recall100", "mrr10", "candidate_recall")


def judgments(z, split):
    result = defaultdict(dict)
    with z.open(f"fiqa/qrels/{split}.tsv") as stream:
        for row in csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8"), delimiter="\t"):
            result[row["query-id"]][row["corpus-id"]] = int(row["score"])
    return result


def measure(ranking, candidates, grades):
    relevant = {d for d, g in grades.items() if g > 0}
    ideal = sorted(grades.values(), reverse=True)
    def ndcg(k):
        dcg = sum((2**grades.get(d, 0)-1)/math.log2(i+2) for i, d in enumerate(ranking[:k]))
        best = sum((2**g-1)/math.log2(i+2) for i, g in enumerate(ideal[:k]))
        return dcg/best if best else 0.
    def recall(docs):
        return len(relevant.intersection(docs))/len(relevant) if relevant else 0.
    return dict(ndcg5=ndcg(5), ndcg10=ndcg(10), ndcg20=ndcg(20),
                recall10=recall(ranking[:10]), recall50=recall(ranking[:50]),
                recall100=recall(ranking[:100]),
                mrr10=next((1/(i+1) for i, d in enumerate(ranking[:10]) if d in relevant), 0.),
                candidate_recall=recall(candidates))


def summarize(rows):
    return {key:round(float(np.mean([r[key] for r in rows])), 6) for key in METRICS}


def pct(samples):
    return {f"p{p}_ms":round(float(np.percentile(samples,p)),3) for p in (50,95,99)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--raw", type=Path, required=True, help="Compact per-query scores TSV")
    parser.add_argument("--dev-count", type=int, default=80)
    args = parser.parse_args()
    with zipfile.ZipFile(args.archive) as z, tempfile.TemporaryDirectory() as root, closing(connect(Path(root)/"fiqa.db")) as db:
        dev, test = judgments(z,"dev"), judgments(z,"test")
        if set(dev) & set(test):
            raise ValueError("Development and test topic IDs overlap")
        queries = {r["_id"]:r["text"] for r in map(json.loads,z.open("fiqa/queries.jsonl"))}
        selected_dev = sorted(random.Random(7001).sample(sorted(dev),args.dev_count))
        exploratory = random.Random(2027).sample(sorted(test),100)
        remaining = sorted(set(test)-set(exploratory))
        random.Random(2028).shuffle(remaining)
        prior = set(exploratory+remaining[:100])
        held = set(test)-prior
        with db:
            db.execute("INSERT INTO company(ticker,cik,name) VALUES('FIQA',1,'FiQA')")
        ids = {}
        start = time.perf_counter()
        batch = []
        def flush():
            if not batch:
                return
            accession = f"fiqa-{len(ids)}"
            save(db,1,accession,"10-K","2021-01-01","","fiqa-evaluation",
                 [("Answer",(doc.get("title","")+" "+doc["text"]).strip()) for doc in batch])
            rows = db.execute("SELECT id FROM passage WHERE filing=? ORDER BY id",(accession,))
            ids.update((r[0],doc["_id"]) for r,doc in zip(rows,batch))
            batch.clear()
        for raw in z.open("fiqa/corpus.jsonl"):
            batch.append(json.loads(raw))
            if len(batch)==500:
                flush()
        flush()
        if len(set(ids.values())) != len(ids) or not {d for group in (dev,test) for g in group.values() for d in g} <= set(ids.values()):
            raise RuntimeError("Corpus/qrels mismatch")
        lexical_seconds = time.perf_counter()-start
        start = time.perf_counter()
        if not sync_vectors(db,max_passages=len(ids))["complete"]:
            raise RuntimeError("Incomplete vectors")
        vector_seconds = time.perf_counter()-start
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        bytes_on_disk = (Path(root)/"fiqa.db").stat().st_size
        def channels(qid):
            q = " ".join(TOKEN.findall(queries[qid])[:32])
            start = time.perf_counter()
            lexical = search(db,q,mode="ranked",limit=100)["items"]
            bm_ms = (time.perf_counter()-start)*1000
            start = time.perf_counter()
            dense = search(db,q,mode="vector",limit=100)["items"]
            dense_ms = (time.perf_counter()-start)*1000
            return lexical,dense,bm_ms,dense_ms
        def score(lex,dense,grades,pool,weight):
            start = time.perf_counter()
            fused = fuse_rankings(lex[:pool],dense[:pool],weight)
            elapsed = (time.perf_counter()-start)*1000
            ranking = [ids[r["passage_id"]] for r in fused]
            return measure(ranking,ranking,grades),elapsed
        dev_scores = defaultdict(list)
        for qid in selected_dev:
            lex,dense,_,_ = channels(qid)
            ranking = [ids[r["passage_id"]] for r in lex]
            dev_scores["ranked"].append(measure(ranking,ranking,dev[qid]))
            for pool in POOLS:
                for weight in WEIGHTS:
                    result,_ = score(lex,dense,dev[qid],pool,weight)
                    dev_scores[f"{pool}/{weight}"].append(result)
        dev_summary = {k:summarize(v) for k,v in dev_scores.items()}
        choice = max((k for k in dev_summary if k!="ranked"),
                     key=lambda k:(dev_summary[k]["ndcg10"],k))
        pool,weight = choice.split("/")
        pool,weight = int(pool),float(weight)
        print(f"Frozen development choice: {choice}",flush=True,file=__import__("sys").stderr)
        records = []
        for i,qid in enumerate(sorted(test)):
            lex,dense,bm_ms,dense_ms = channels(qid)
            grades = test[qid]
            lrank = [ids[r["passage_id"]] for r in lex]
            drank = [ids[r["passage_id"]] for r in dense]
            fused,fuse_ms = score(lex,dense,grades,pool,weight)
            records.append(dict(qid=qid,split="untouched" if qid in held else "previous",
                ranked=measure(lrank,lrank,grades),vector=measure(drank,drank,grades),fusion=fused,
                bm_ms=bm_ms,dense_ms=dense_ms,fusion_ms=bm_ms+dense_ms+fuse_ms))
            if (i+1)%100==0:
                print(f"Evaluated {i+1}/{len(test)}",flush=True,file=__import__("sys").stderr)
        def report(rows):
            delta = np.array([r["fusion"]["ndcg10"]-r["ranked"]["ndcg10"] for r in rows])
            rng = np.random.default_rng(7002)
            means = np.array([rng.choice(delta,len(delta),replace=True).mean() for _ in range(5000)])
            return dict(queries=len(rows),methods={m:summarize([r[m] for r in rows]) for m in ("ranked","vector","fusion")},
                        latency={m:pct([r[k] for r in rows]) for m,k in (("ranked","bm_ms"),("vector","dense_ms"),("fusion_channel_sum","fusion_ms"))},
                        paired_ndcg10=dict(mean=round(float(delta.mean()),6),bootstrap95=[round(float(x),6) for x in np.percentile(means,[2.5,97.5])],
                            wins=int((delta>1e-9).sum()),ties=int((abs(delta)<=1e-9).sum()),losses=int((delta< -1e-9).sum())))
        with args.raw.open("w",encoding="utf-8",newline="") as f:
            writer=csv.writer(f,delimiter="\t",lineterminator="\n")
            writer.writerow(["qid","split"]+[f"{m}_{k}" for m in ("ranked","vector","fusion") for k in METRICS]+["bm_ms","dense_ms","fusion_ms"])
            for r in records:
                writer.writerow([r["qid"],r["split"]]+[f"{r[m][k]:.6f}" for m in ("ranked","vector","fusion") for k in METRICS]+[f"{r[k]:.3f}" for k in ("bm_ms","dense_ms","fusion_ms")])
        print(json.dumps(dict(dataset="BEIR FiQA (non-SEC Q&A)", archive_sha256=hashlib.sha256(args.archive.read_bytes()).hexdigest(),
            documents=len(ids), development_queries=len(selected_dev), development_seed=7001, developmental_grid=dev_summary,
            selected=dict(pool=pool,weight=weight), untouched=report([r for r in records if r["split"]=="untouched"]),
            all_test=report(records),previously_examined=report([r for r in records if r["split"]=="previous"]),
            protocol="First 32 Unicode tokens; same query for channels. Fusion latency is sum of separately timed channel calls plus fusion, not a single API call. Development selected only by nDCG@10; test was not used to tune.",
            index=dict(lexical_seconds=round(lexical_seconds,3),vector_seconds=round(vector_seconds,3),database_bytes=bytes_on_disk,
                       peak_rss_platform_units=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss),
            environment=dict(platform=platform.platform(),python=platform.python_version(),sqlite=sqlite3.sqlite_version,numpy=np.__version__)),indent=2))


if __name__ == "__main__":
    main()
