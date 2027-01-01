"""Frozen SEC evidence pilot. Run from repository root with PYTHONPATH=."""
import hashlib
import json
import math
import statistics
from pathlib import Path
from contextlib import closing
from edgardb.store import connect,save
from edgardb.research import search

ROOT=Path(__file__).parent/"rc2"
QUESTIONS=[
    ("dev","How much did Apple report in total net sales?",[0]),
    ("dev","What was Apple's net income?",[1]),
    ("validation","Find Amazon's balance sheet total assets.",[4]),
    ("test","Compare Microsoft and Nvidia revenue for fiscal 2025.",[2,3]),
    ("test","Which Alphabet statement gives comparative revenues through 2024?",[5]),
]


def evaluate():
    cases=json.loads((ROOT/"financial-reconciliation.json").read_text())["cases"]
    events=[json.loads(line) for f in sorted(ROOT.glob("sec-events-*.jsonl")) for line in f.read_text().splitlines()]
    filings={x["accession"]:x for x in events if x["event"]=="filing"}
    if len(filings)!=950 or sum(x["passages"] for x in filings.values())!=612412:
        raise ValueError("Corpus mismatch")
    docs={}
    manifest=[]
    for c in cases:
        row=c["primary_evidence"]
        body="\n".join(row["primary_row"])
        digest=hashlib.sha256(body.encode()).hexdigest()
        if digest!=row["normalized_row_sha256"] or filings[c["accession"]]["ticker"]!=c["ticker"]:
            raise ValueError("Row evidence mismatch")
        docs.setdefault(c["accession"],[]).append((row["statement_heading"],body))
        manifest.append(dict(accession=c["accession"],sha256=digest,url=c["url"]))
    with closing(connect(":memory:")) as db:
        for cik,(a,parts) in enumerate(docs.items(),1):
            e=filings[a]
            db.execute("INSERT INTO company(ticker,cik,name) VALUES(?,?,?)",(e["ticker"],cik,e["ticker"]))
            db.commit()
            save(db,cik,a,e["form"],e["filed"],"",cases[next(i for i,c in enumerate(cases) if c["accession"]==a)]["url"],parts)
        owners={}
        rows=[]
        for split,q,targets in QUESTIONS:
            for i in targets:
                if owners.setdefault(cases[i]["ticker"],split)!=split:
                    raise ValueError("Issuer leakage")
            for mode in ("lexical","ranked"):
                hits=search(db,q.rstrip("?."),limit=100,mode=mode)["items"]
                ids=[r["passage_id"]-1 for r in hits]
                ranks=[i+1 for i,x in enumerate(ids) if x in targets]
                def dcg(rs,k):
                    return sum(1/math.log2(r+1) for r in rs if r<=k)
                rows.append(dict(split=split,query=q,mode=mode,relevant=targets,ranking=ids,
                    mrr=1/ranks[0] if ranks else 0,
                    **{f"ndcg{k}":dcg(ranks,k)/dcg(range(1,len(targets)+1),k) for k in (5,10)},
                    **{f"recall{k}":sum(r<=k for r in ranks)/len(targets) for k in (10,100)}))
    return dict(source="Agent-written questions and weak labels from six RC2 primary rows",
        independent=False,manifest=manifest,rows=rows,
        mean_ndcg10={m:statistics.mean(r["ndcg10"] for r in rows if r["mode"]==m) for m in ("lexical","ranked")})


if __name__=="__main__":
    print(json.dumps(evaluate(),indent=2))
