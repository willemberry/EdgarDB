"""Offline, blinded grading and adjudication of frozen SEC candidate pairs."""
import argparse
import hashlib
import json
from pathlib import Path


def digest(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()


def agreement(a,b):
    if not a or set(a)!=set(b):
        raise ValueError("Require identical non-empty pairs")
    observed=sum(a[k]==b[k] for k in a)/len(a)
    chance=sum(list(a.values()).count(i)*list(b.values()).count(i) for i in range(4))/len(a)**2
    return dict(pairs=len(a),exact=observed,kappa=(observed-chance)/(1-chance) if chance<1 else None)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("pairs",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--reviewer",required=True)
    parser.add_argument("--adjudicate",nargs=2,type=Path)
    args=parser.parse_args()
    pairs=json.loads(args.pairs.read_text())
    keys=[p["id"] for p in pairs]
    if not keys or len(keys)!=len(set(keys)):
        parser.error("Expected distinct candidate IDs")
    fingerprint=digest(pairs)
    grades={}
    if args.adjudicate:
        a,b=[json.loads(f.read_text()) for f in args.adjudicate]
        if any(x["dataset"]!=fingerprint or x["stage"]!="grade" or set(x["grades"])!=set(keys)
               or any(type(v) is not int or v not in range(4) for v in x["grades"].values()) for x in (a,b)):
            parser.error("Require complete first-round grades for these pairs")
        if len({a["reviewer"],b["reviewer"],args.reviewer})!=3:
            parser.error("Require distinct reviewer IDs")
        print(agreement(a["grades"],b["grades"]))
        grades={k:v for k,v in a["grades"].items() if b["grades"][k]==v}
    for p in pairs:
        if p["id"] in grades:
            continue
        print(json.dumps({k:p[k] for k in ("question","cutoff","url","body")},indent=2))
        while True:
            value=input("0 irrelevant / 1 contextual / 2 partial / 3 direct > ")
            if value in ("0","1","2","3"):
                grades[p["id"]]=int(value)
                break
    with args.output.open("x") as out:
        json.dump(dict(dataset=fingerprint,reviewer=args.reviewer,grades=grades,
                       stage="adjudication" if args.adjudicate else "grade"),out,indent=2)


if __name__=="__main__":
    main()
