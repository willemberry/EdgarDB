"""Reconstruct P@10 from per-topic recall and original qrel denominators."""
import gzip
import json
import sys
import statistics
import zipfile
from evaluate_fusion import judgments
from pathlib import Path

if __name__=="__main__":
    with zipfile.ZipFile(sys.argv[1]) as archive:
        grades=judgments(archive,"test")
    data=Path(sys.argv[2])
    with gzip.open(data,"rt") as raw:
        rows=[r for r in map(json.loads,raw) if r["split"]=="test"]
    if len(rows)!=len(grades) or {r["qid"] for r in rows}!=set(grades):
        raise ValueError("Incomplete test records")
    for method in rows[0]["scores"]:
        counts=[r["scores"][method]["recall10"]*sum(g>0 for g in grades[r["qid"]].values()) for r in rows]
        if any(abs(n-round(n))>1e-8 or not 0<=round(n)<=10 for n in counts):
            raise ValueError("Invalid hit counts")
        print(method,round(statistics.mean(counts)/10,6))
