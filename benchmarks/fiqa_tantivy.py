"""Full FiQA Tantivy retrieval, compared to frozen per-topic EdgarDB results."""
import gzip
import hashlib
import json
import resource
import sys
import tempfile
import time
import zipfile
from pathlib import Path
import numpy as np
import tantivy
from evaluate_fusion import judgments, measure, summarize
from edgardb.research import TOKEN


def run(archive,folder):
    if hashlib.sha256(archive.read_bytes()).hexdigest()!="32c7df99ed21252fdfb2cf3f5673502a8d245ee0c44c4a133570d92ce2b3ad02":
        raise ValueError("Unexpected FiQA archive")
    with zipfile.ZipFile(archive) as z:
        docs=sorted(map(json.loads,z.open("fiqa/corpus.jsonl")),key=lambda r:r["_id"])
        queries={r["_id"]:r["text"] for r in map(json.loads,z.open("fiqa/queries.jsonl"))}
        grades=judgments(z,"test")
    builder=tantivy.SchemaBuilder()
    builder.add_text_field("body",stored=True)
    builder.add_text_field("identity",stored=True,index_option="basic",tokenizer_name="raw")
    start=time.perf_counter()
    index=tantivy.Index(builder.build(),path=folder)
    writer=index.writer(num_threads=1)
    for r in docs:
        doc=tantivy.Document()
        doc.add_text("body","Answer "+(r.get("title","")+" "+r["text"]).strip())
        doc.add_text("identity",r["_id"])
        writer.add_document(doc)
    writer.commit()
    writer.wait_merging_threads()
    index.reload()
    searcher=index.searcher()
    build=time.perf_counter()-start
    results=[]
    for qid in sorted(grades):
        tokens=TOKEN.findall(queries[qid])[:32]
        start=time.perf_counter()
        q=index.parse_query(" OR ".join('"'+t+'"' for t in dict.fromkeys(tokens)),["body"])
        hits=searcher.search(q,100).hits
        ranking=[searcher.doc(address).get_first("identity") for _,address in hits]
        elapsed=time.perf_counter()-start
        score=measure(ranking,ranking,grades[qid])
        score["precision10"]=sum(grades[qid].get(d,0)>0 for d in ranking[:10])/10
        results.append(dict(qid=qid,scores=score,ms=elapsed*1000))
    with gzip.open("research/full/topics.jsonl.gz","rt") as fp:
        ref={r["qid"]:r["scores"]["bm25"]["ndcg10"] for r in map(json.loads,fp) if r["split"]=="test"}
    delta=np.array([r["scores"]["ndcg10"]-ref[r["qid"]] for r in results])
    means=np.random.default_rng(7102).choice(delta,(10000,len(delta))).mean(axis=1)
    print(json.dumps(dict(version=tantivy.__version__,build_seconds=build,
        bytes=sum(p.stat().st_size for p in Path(folder).iterdir() if p.is_file()),
        peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,topics=len(results),
        scores=summarize([r["scores"] for r in results]),
        precision10=float(np.mean([r["scores"]["precision10"] for r in results])),
        latency_ms=np.percentile([r["ms"] for r in results],[50,95,99]).tolist(),
        delta_ndcg10=float(delta.mean()),paired_ci=np.percentile(means,[2.5,97.5]).tolist()),indent=2))
    with open(sys.argv[2],"w") as out:
        for r in results:
            print(json.dumps(r),file=out)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as folder:
        run(Path(sys.argv[1]),folder)
