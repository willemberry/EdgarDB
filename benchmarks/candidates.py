"""Select real passages for blinded human review. No relevance labels assigned."""
import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

TOPICS=[
    ("AAPL","Risk factors","supply","What could disrupt Apple's access to supplies?"),
    ("MSFT","Management discussion","revenue","Which business drivers changed Microsoft's reported revenue?"),
    ("NVDA","Risk factors","export","How could export controls limit Nvidia's addressable market?"),
    ("XOM","Management discussion","capital","What capital spending does ExxonMobil discuss?"),
    ("AMZN","Management discussion","cash","How does Amazon explain changes in operating cash flow?"),
    ("GOOGL","Risk factors","advertising","What threatens Alphabet's advertising revenue?"),
    ("META","Management discussion","expenses","Which operating expenses changed at Meta?"),
    ("JPM","Management discussion","credit","How does JPMorgan describe credit trends?"),
    ("WMT","Management discussion","inventory","What inventory trends does Walmart discuss?"),
    ("COST","Risk factors","membership","How could membership trends affect Costco?"),
    ("CVX","Risk factors","price","How do commodity price changes affect Chevron?"),
    ("PFE","Risk factors","patent","What exposure does Pfizer have to patent expiration?"),
]


def select(db):
    result=[]
    for i,(ticker,section,term,q) in enumerate(TOPICS):
        rows=db.execute("""SELECT f.id,f.url,f.filed,c.cik,p.body FROM filing f JOIN company c USING(cik)
            JOIN passage p ON p.filing=f.id WHERE c.ticker=? AND f.sample=0 AND f.form='10-K'
            AND f.filed<='2025-12-31' AND p.section=? AND instr(lower(p.body),?)>0
            AND length(p.body) BETWEEN 160 AND 850 ORDER BY f.filed DESC,f.id,p.id LIMIT 10""",
            (ticker,section,term))
        seen=set()
        for acc,url,filed,cik,body in rows:
            h=hashlib.sha256(body.encode()).hexdigest()
            if h in seen:
                continue
            seen.add(h)
            result.append(dict(id=f"{ticker}-{h}",question_id=ticker,question=q,ticker=ticker,cik=cik,
                accession=acc,section=section,cutoff="2025-12-31",filed=filed,url=url,body=body,
                body_sha256=h,split=["dev","validation","test"][i%3],grade=None,
                provenance="agent question, keyword candidate",status="unjudged"))
            if len(seen)==2:
                break
    return result


if __name__=="__main__":
    with closing(sqlite3.connect(Path(sys.argv[1]).resolve().as_uri()+"?mode=ro",uri=True)) as db:
        print(json.dumps(select(db),indent=2))
