"""Explicit opt-in, bounded, resumable SEC multi-issuer benchmark (no paid services)."""
import argparse
import asyncio
import json
import platform
import resource
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from edgardb.sec import AccessDenied, Client, ingest
from edgardb.store import audit_index, connect

ISSUERS = "AAPL MSFT NVDA AMZN GOOGL META JPM BAC GS WMT COST XOM CVX UNH JNJ PFE CAT GE UPS KO".split()
FORMS = {"10-K","10-Q","8-K","10-K/A","10-Q/A","8-K/A"}


async def run(args):
    client = Client()
    events = []
    rows = []
    start = time.perf_counter()
    def emit(event):
        events.append(event)
        with args.events.open("a",encoding="utf-8") as output:
            output.write(json.dumps(event)+"\n")
    with closing(connect(args.database)) as db:
        if db.execute("SELECT 1 FROM filing WHERE sample=1").fetchone():
            raise ValueError("Use a dedicated live database, not demo data")
        def issuer_counts(ticker):
            return dict(db.execute("""SELECT f.form,count(DISTINCT f.id) FROM filing f
                WHERE f.cik=(SELECT cik FROM company WHERE ticker=?) AND f.filed BETWEEN ? AND ?
                AND f.sample=0 GROUP BY f.form""",(ticker,args.start,args.end)))
        for ticker in args.issuers:
            pinned = 34088 if ticker=="XOM" and args.end<="2025-12-31" else None
            if pinned and db.execute("SELECT 1 FROM company WHERE ticker=? AND cik<>?",(ticker,pinned)).fetchone():
                raise ValueError("Use a fresh cohort database for historical XOM")
            before = issuer_counts(ticker)
            remaining = args.per_issuer-sum(n for f,n in before.items() if f in FORMS)
            error = None
            if remaining>0:
                try:
                    await ingest(db,[ticker],start=args.start,end=args.end,forms=FORMS,client=client,
                                 max_filings=remaining,observer=emit,issuer_cik=pinned)
                except AccessDenied:
                    emit(dict(event="issuer_failure",ticker=ticker,error="AccessDenied"))
                    rows.append(dict(ticker=ticker,before=before,after=issuer_counts(ticker),error="AccessDenied"))
                    break
                except (ValueError,OSError,RuntimeError) as exc:
                    error=type(exc).__name__
                    emit(dict(event="issuer_failure",ticker=ticker,error=error))
            after=issuer_counts(ticker)
            rows.append(dict(ticker=ticker,before=before,after=after,error=error,pinned_cik=pinned))
        integrity = audit_index(db)
        db.execute("PRAGMA wal_checkpoint(PASSIVE)")
        totals = dict(db.execute("SELECT form,count(*) FROM filing WHERE sample=0 GROUP BY form"))
        passages = db.execute("SELECT count(*) FROM passage").fetchone()[0]
    sums={}
    for field in ("retrieval_seconds","parsing_seconds","persistence_seconds","extraction_seconds"):
        sums[field]=round(sum(e.get(field,0) for e in events),3)
    return dict(dataset="Live SEC primary documents; persistent resume database",start=args.start,end=args.end,
        issuers=rows,forms=totals,passages=passages,request_attempts=client.requests,retries=client.retries,
        request_attempt_seconds_including_backoff=round(client.request_seconds,3),
        phase_sums_seconds=sums,phase_note="Request and document retrieval durations may overlap. Parsing includes normalization/segmentation; persistence includes FTS triggers. Only current run phase timings.",
        elapsed_seconds=round(time.perf_counter()-start,3),database_bytes=args.database.stat().st_size,
        peak_rss_platform_units=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        python=platform.python_version(),sqlite=sqlite3.sqlite_version,platform=platform.platform(),
        integrity=integrity)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute",action="store_true",help="Acknowledge real SEC network requests")
    parser.add_argument("--database",type=Path,required=True)
    parser.add_argument("--events",type=Path,required=True)
    parser.add_argument("--issuers",nargs="+",default=ISSUERS)
    parser.add_argument("--per-issuer",type=int,default=50)
    parser.add_argument("--start",default="2020-01-01")
    parser.add_argument("--end",default="2025-12-31")
    args=parser.parse_args()
    if not args.execute or not 1<=args.per_issuer<=100 or not 1<=len(args.issuers)<=20:
        parser.error("Specify --execute and bounded issuer/filing limits")
    from datetime import date
    if date.fromisoformat(args.start)>date.fromisoformat(args.end):
        parser.error("Inverted date range")
    print(json.dumps(asyncio.run(run(args)),indent=2))


if __name__=="__main__":
    main()
