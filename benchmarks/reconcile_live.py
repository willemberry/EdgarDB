"""Reconcile a predeclared set of original 10-K statement lines and Company Facts.

Manually inspected normalized primary filing rows, years, and units. Numeric
expectations are USD, not values inferred by reading the Company Facts API.
This is a targeted reconciliation, not an audited financial statement.
"""
import argparse
import hashlib
import json
import re
from contextlib import closing
from datetime import date, timedelta

from edgardb.finance import statements
from edgardb.store import connect, audit_index

# ticker, accession, report, metric, dollars, original statement title, row sequence.
CASES=[
    ("AAPL","0000320193-25-000079","2025-09-27","revenue",416161000000,
     "CONSOLIDATED STATEMENTS OF OPERATIONS",["Total net sales 416,161 391,035 383,285"]),
    ("AAPL","0000320193-25-000079","2025-09-27","net_income",112010000000,
     "CONSOLIDATED STATEMENTS OF OPERATIONS",["Net income $ 112,010 $ 93,736 $ 96,995"]),
    ("MSFT","0000950170-25-100235","2025-06-30","revenue",281724000000,
     "INCOME STATEMENTS",["Total revenue","281,724","245,122","211,915"]),
    ("NVDA","0001045810-25-000023","2025-01-26","revenue",130497000000,
     "Consolidated Statements of Income",["Revenue $ 130,497 $ 60,922 $ 26,974"]),
    ("AMZN","0001018724-25-000004","2024-12-31","assets",624894000000,
     "CONSOLIDATED BALANCE SHEETS",["Total assets $ 527,854 $ 624,894"]),
    ("GOOGL","0001652044-25-000014","2024-12-31","revenue",350018000000,
     "CONSOLIDATED STATEMENTS OF INCOME",["Revenues $ 282,836 $ 307,394 $ 350,018"]),
]


def reconcile(db):
    cases=[]
    for ticker,accession,end,metric,expected,heading,row in CASES:
        f=db.execute("""SELECT f.* FROM filing f JOIN company c ON c.cik=f.cik
            WHERE c.ticker=? AND f.id=? AND f.sample=0""",(ticker,accession)).fetchone()
        if not f:
            cases.append(dict(ticker=ticker,accession=accession,metric=metric,status="not_in_corpus"))
            continue
        bodies=[r["body"] for r in db.execute("SELECT body FROM passage WHERE filing=? ORDER BY id",(accession,))]
        evidence=None
        for i,text in enumerate(bodies):
            if text==heading:
                for j in range(i+1,min(i+100,len(bodies))):
                    if bodies[j:j+len(row)]==row:
                        evidence=dict(statement_heading=heading,primary_row=row,
                            context=bodies[i:min(i+10,j)],normalized_row_sha256=hashlib.sha256("\n".join(row).encode()).hexdigest())
                        break
            if evidence:
                break
        sheet=next((r for r in statements(db,f["cik"],as_of=f["filed"],years=100) if r["end"]==end),None)
        actual=sheet["values"][metric] if sheet else None
        sources=sheet["sources"].get(metric,[]) if sheet else []
        cutoff=(date.fromisoformat(f["filed"])-timedelta(days=1)).isoformat()
        old=statements(db,f["cik"],as_of=cutoff,years=100)
        no_lookahead=all(src["filed"]<=cutoff for r in old for srcs in r["sources"].values() for src in srcs)
        matched=bool(evidence and actual==expected and any(s["accession"]==accession and s["source"]=="companyfacts" for s in sources) and no_lookahead)
        cases.append(dict(ticker=ticker,accession=accession,period=end,filed=f["filed"],url=f["url"],metric=metric,
            expected_usd=expected,api_usd=actual,provenance=sources,primary_evidence=evidence,
            earlier_cutoff=cutoff,no_lookahead=no_lookahead,status="matched" if matched else "failed"))
    anomalies=[]; fact_count=0; local=0
    for r in db.execute("""SELECT fact.*,f.cik local_cik,f.filed local_filed FROM fact
        LEFT JOIN filing f ON f.id=fact.accession WHERE fact.source='companyfacts'"""):
        fact_count+=1
        valid=True
        try:
            end=date.fromisoformat(r["end"]); filed=date.fromisoformat(r["filed"])
            valid=end<=filed and (not r["start"] or date.fromisoformat(r["start"])<=end)
            valid=valid and bool(re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}",r["accession"]))
        except (ValueError,TypeError):
            valid=False
        if r["local_cik"] is not None:
            local+=1
            valid=valid and r["local_cik"]==r["cik"] and r["local_filed"]==r["filed"]
        if not valid:
            anomalies.append(dict(cik=r["cik"],accession=r["accession"],metric=r["metric"],filed=r["filed"],end=r["end"]))
    return dict(cases=cases,matched=sum(c["status"]=="matched" for c in cases),case_count=len(cases),
        provenance=dict(companyfacts_observations=fact_count,local_accession_matches=local,
            outside_bounded_primary_corpus=fact_count-local,structural_anomalies=len(anomalies),examples=anomalies[:20]),
        note="Structural provenance validates dates and accession identity, not all numeric values. Six selected primary table values independently reconciled. No retroactive vintage reconstruction.")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("database")
    a=p.parse_args()
    with closing(connect(a.database)) as db:
        result=reconcile(db)
        result["integrity"]=audit_index(db)
        print(json.dumps(result,indent=2,allow_nan=False))


if __name__=="__main__":
    main()
