"""Evaluate against the published BEIR FiQA test qrels; no data is committed."""
import argparse
import csv
import hashlib
import io
import json
import math
import random
import tempfile
import time
import zipfile
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from edgardb.research import TOKEN, search
from edgardb.store import connect, save
from edgardb.vectors import sync_vectors


def metrics(ranking, grades, k=10):
    dcg = sum((2**grades.get(doc,0)-1)/math.log2(i+2) for i,doc in enumerate(ranking[:k]))
    ideal = sum((2**g-1)/math.log2(i+2) for i,g in enumerate(sorted(grades.values(), reverse=True)[:k]))
    relevant = {doc for doc,g in grades.items() if g>0}
    return dict(ndcg=dcg/ideal if ideal else 0,
                recall=len(relevant.intersection(ranking[:k]))/len(relevant) if relevant else 0,
                mrr=next((1/(i+1) for i,d in enumerate(ranking[:k]) if d in relevant),0))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("--queries",type=int,default=100)
    p.add_argument("--offset",type=int,default=0,help="Disjoint window into the seed-2027 shuffled test IDs")
    p.add_argument("--modes",nargs="+",choices=["lexical","hybrid","vector","ranked"],default=["lexical","hybrid","vector","ranked"])
    a=p.parse_args()
    with zipfile.ZipFile(a.archive) as z, tempfile.TemporaryDirectory() as root, closing(connect(str(Path(root)/"fiqa.db"))) as db:
        grades=defaultdict(dict)
        with z.open("fiqa/qrels/test.tsv") as stream:
            for row in csv.DictReader(io.TextIOWrapper(stream,encoding="utf-8"),delimiter="\t"):
                grades[row["query-id"]][row["corpus-id"]]=int(row["score"])
        queries={row["_id"]:row["text"] for row in map(json.loads,z.open("fiqa/queries.jsonl"))}
        if not 1 <= a.queries or a.offset < 0 or a.queries+a.offset > len(grades):
            p.error("Query count exceeds held-out test set")
        exploratory=random.Random(2027).sample(sorted(grades),100)
        remaining=sorted(set(grades)-set(exploratory))
        random.Random(2028).shuffle(remaining)
        sequence=exploratory+remaining
        selected=sorted(sequence[a.offset:a.offset+a.queries])
        with db:
            db.execute("INSERT INTO company(ticker,cik,name) VALUES('FIQA',1,'FiQA evaluation corpus')")
        ids={}
        batch=[]
        n=0
        start=time.perf_counter()
        def flush():
            nonlocal n
            if not batch:
                return
            filing=f"fiqa-{n}"
            save(db,1,filing,"10-K","2021-01-01","","fiqa-evaluation",
                 [("Answer", (r.get("title","")+" "+r["text"]).strip()) for r in batch])
            rows=db.execute("SELECT id FROM passage WHERE filing=? ORDER BY id",(filing,)).fetchall()
            ids.update((row["id"],doc["_id"]) for row,doc in zip(rows,batch))
            n+=len(batch)
            batch.clear()
        for raw in z.open("fiqa/corpus.jsonl"):
            batch.append(json.loads(raw))
            if len(batch)==500:
                flush()
        flush()
        if len(ids)!=n or not {doc for q in selected for doc in grades[q]} <= set(ids.values()):
            raise RuntimeError("Corpus/qrels mismatch")
        synced=sync_vectors(db,max_passages=n)
        if not synced["complete"]:
            raise RuntimeError("Incomplete vector index")
        index_seconds=time.perf_counter()-start
        scores={mode:[] for mode in a.modes}
        per_query=[]
        for qid in selected:
            # Same normalization across modes; CLI accepts at most 32 tokens.
            query=" ".join(TOKEN.findall(queries[qid])[:32])
            row={"qid":qid}
            for mode in scores:
                result=search(db,query,mode=mode,limit=10) if query else {"items":[]}
                measured=metrics([ids[r["passage_id"]] for r in result["items"]],grades[qid])
                scores[mode].append(measured)
                row[mode]=measured
            per_query.append(row)
        print(json.dumps(dict(dataset="BEIR FiQA test (published judgments, non-SEC community Q&A)",
            archive_sha256=hashlib.sha256(a.archive.read_bytes()).hexdigest(),
            documents=n, test_queries=len(grades), evaluated=len(selected), seed=2027, confirmation_seed=2028, sample_offset=a.offset,
            k=10, index_and_vector_seconds=round(index_seconds,3), vector_index=synced,
            normalization="First 32 Unicode tokens, no phrase syntax, same input for all modes",
            means={mode:{key:round(sum(r[key] for r in vals)/len(vals),6) for key in ("ndcg","recall","mrr")} for mode,vals in scores.items()},
            per_query=per_query),indent=2))


if __name__=="__main__":
    main()
