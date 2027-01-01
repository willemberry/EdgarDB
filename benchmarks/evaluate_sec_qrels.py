"""Evaluate supplied SEC passage judgments on a verified database snapshot.

Judgment source must be declared; the program does not create or certify labels.
JSON structure: {"source":"...", "independent":false, "queries":[
 {"id":"q1","query":"debt maturity","filters":{"ticker":"AAA"},
  "relevant":[{"accession":"...","section":"Risk factors","body_sha256":"...","grade":1}]}]}
"""
import argparse
import hashlib
import json
from contextlib import closing
from pathlib import Path

from edgardb.operations import DB_NAME, verify_snapshot
from edgardb.research import search
from edgardb.store import connect
from evaluate_fusion import measure, summarize


def identity(accession, section, body):
    return accession,section,hashlib.sha256(body.encode("utf-8")).hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("snapshot",type=Path)
    p.add_argument("judgments",type=Path)
    a=p.parse_args()
    snap=verify_snapshot(a.snapshot)
    labels=json.loads(a.judgments.read_text(encoding="utf-8"))
    if not labels.get("source") or type(labels.get("independent")) is not bool or not labels.get("queries"):
        p.error("Require source, declared independent status and query judgments")
    rows=[]
    with closing(connect(a.snapshot/DB_NAME,readonly=True)) as db:
        for q in labels["queries"]:
            grades={}
            for r in q["relevant"]:
                key=(r["accession"],r["section"],r["body_sha256"])
                if key in grades or type(r["grade"]) is not int or not 0<=r["grade"]<=3:
                    raise ValueError("Duplicate or invalid relevance judgment")
                grades[key]=r["grade"]
                if not any(identity(x[0],x[1],x[2])==key for x in db.execute(
                    "SELECT filing,section,body FROM passage WHERE filing=? AND section=?",key[:2])):
                    raise ValueError("Judged passage missing from frozen snapshot")
            if not any(grades.values()):
                raise ValueError("Each query requires a positive judgment")
            row={"qid":q["id"]}
            filters=q.get("filters",{})
            if not set(filters)<={"ticker","company","form","section","start","end"}:
                raise ValueError("Unknown judgment filter")
            for mode in ("ranked","fusion"):
                result=search(db,q["query"],mode=mode,limit=100,**filters)
                ranking=[]
                for hit in result["items"]:
                    passage=db.execute("SELECT filing,section,body FROM passage WHERE id=?",(hit["passage_id"],)).fetchone()
                    key=identity(*passage)
                    if key not in ranking:
                        ranking.append(key)
                row[mode]=measure(ranking,ranking,grades)
            rows.append(row)
    if len({row["qid"] for row in rows})!=len(rows):
        raise ValueError("Duplicate query ID")
    print(json.dumps(dict(snapshot_sha256=snap["sha256"],source=labels["source"],
        independent_claimed_by_label_provider=labels["independent"],judgments_sha256=hashlib.sha256(a.judgments.read_bytes()).hexdigest(),
        means={mode:summarize([row[mode] for row in rows]) for mode in ("ranked","fusion")},
        per_query=rows),indent=2))


if __name__=="__main__":
    main()
