"""Open-loop synthetic load with finite outstanding work and bounded histograms."""
import argparse
import json
import math
import os
import platform
import queue
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path

from benchmarks.stress_release import rss_kib, TOPICS
from edgardb.store import connect, save, audit_index
from edgardb.sec import demo
from edgardb.finance import statements
from edgardb.operations import compact_index, create_snapshot, verify_snapshot
from edgardb.vectors import sync_vectors
from edgardb.research import search


class Histogram:
    def __init__(self):
        self.bins=[0]*30002

    def add(self,seconds):
        self.bins[min(30001,max(0,math.ceil(1000*seconds)))]+=1

    def report(self):
        n=sum(self.bins)
        result={"count":n,"overflow":self.bins[-1]}
        for p in (50,95,99):
            total=0
            for i,count in enumerate(self.bins):
                total+=count
                if total>=math.ceil(n*p/100):
                    result[f"p{p}_ms"]=i if n and i<=30000 else None
                    break
        return result


def checkpoint(directory,cap,elapsed,offered,dropped,completed,errors,rss):
    """Publish counters to an operator-owned run directory, never as final evidence."""
    record=dict(complete=False,cap=cap,elapsed_s=elapsed,offered=offered,
                dropped=dropped,completed_reads=completed,errors=errors,rss_kib=rss)
    with tempfile.NamedTemporaryFile("w",dir=directory,delete=False) as out:
        json.dump(record,out)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name,directory/f"partial-{cap}.json")


def stage(folder,limit,seconds,rate,progress=None):
    path=folder/"stage.db"
    with closing(connect(path)) as db:
        demo(db)
        db.execute("INSERT INTO company(ticker,cik,name) VALUES('SYN',999,'Generated')")
        db.commit()
        for i in range(100):
            save(db,999,str(i),"10-K","2025-01-01","","fixture",
                 [("Risk",f"{TOPICS[j%4]} item {j}") for j in range(100)])
        sync_vectors(db,max_passages=20000)
    work=queue.Queue(limit)
    permits=threading.BoundedSemaphore(limit)
    lock=threading.Lock()
    modes=["ranked","vector","fusion","financials"]
    hist={m:Histogram() for m in modes+["queue","write"]}
    stop=threading.Event()
    failures=[]
    errors=0
    ready=threading.Barrier(4,timeout=30)

    def fail(exc):
        nonlocal errors
        with lock:
            errors+=1
            if len(failures)<5:
                failures.append(str(exc))

    def worker():
        with closing(connect(path)) as db:
            ready.wait()
            while True:
                task=work.get()
                if task is None:
                    return
                mode,due=task
                try:
                    wait=time.monotonic()-due
                    if mode=="financials":
                        result=statements(db,320193,as_of="2025-12-31")
                        if not result or any(s["filed"]>"2025-12-31" for row in result for ss in row["sources"].values() for s in ss):
                            raise ValueError("cutoff")
                    else:
                        hits=search(db,"debt liquidity",ticker="SYN",mode=mode,limit=5)["items"]
                        if len(hits)!=5 or any(h["ticker"]!="SYN" for h in hits):
                            raise ValueError("filter")
                    elapsed=time.monotonic()-due
                    with lock:
                        hist[mode].add(elapsed)
                        hist["queue"].add(wait)
                except Exception as exc:
                    fail(exc)
                finally:
                    permits.release()

    def writer():
        with closing(connect(path)) as db:
            ready.wait()
            i=0
            while not stop.is_set():
                start=time.monotonic()
                try:
                    save(db,999,"rolling","8-K","2025-02-01","","fixture",[("Other",f"update {i}")]*10)
                    sync_vectors(db,max_passages=100)
                    if i%5==0:
                        compact_index(db,merge_pages=16,vacuum_pages=0)
                    if i==0:
                        create_snapshot(db,folder/"backup")
                        verify_snapshot(folder/"backup")
                    hist["write"].add(time.monotonic()-start)
                except Exception as exc:
                    fail(exc)
                i+=1
                stop.wait(.1)

    threads=[threading.Thread(target=f) for f in (worker,worker,writer)]
    for thread in threads:
        thread.start()
    ready.wait()
    dropped=0
    rss=[]
    wal=0
    cpu=time.process_time()
    start=time.monotonic()
    for i in range(rate*seconds):
        due=start+i/rate
        delay=due-time.monotonic()
        if delay>0:
            time.sleep(delay)
        if i%rate==0:
            rss.append(rss_kib())
            if progress and i and i%(rate*60)==0:
                with lock:
                    completed=sum(hist["queue"].bins)
                    failed=errors
                try:
                    checkpoint(progress,limit,i//rate,i,dropped,completed,failed,rss[-1])
                except OSError as exc:
                    print(f"Checkpoint disabled: {exc}",file=__import__("sys").stderr)
                    progress=None
            journal=Path(str(path)+"-wal")
            if journal.exists():
                wal=max(wal,journal.stat().st_size)
        if permits.acquire(False):
            work.put_nowait((modes[i%4],due))
        else:
            dropped+=1
    for _ in range(2):
        work.put(None)
    for t in threads[:2]:
        t.join()
    elapsed=time.monotonic()-start
    stop.set()
    threads[-1].join()
    cpu=time.process_time()-cpu
    with closing(connect(path)) as db:
        ok=audit_index(db)["ok"]
        coverage=list(db.execute("SELECT (SELECT count(*) FROM passage_vector),count(*) FROM passage").fetchone())
    result={k:v.report() for k,v in hist.items()}
    return dict(outstanding_cap=limit,offered=rate*seconds,dropped=dropped,errors=errors,examples=failures,
        qps=round(result["queue"]["count"]/elapsed,2),wall=elapsed,cpu_seconds=cpu,latency=result,
        rss_kib=rss,wal_peak_sample_bytes=wal,db_bytes=path.stat().st_size,integrity=ok,coverage=coverage)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--seconds",type=int,default=8)
    parser.add_argument("--rate",type=int,default=600)
    parser.add_argument("--caps",type=int,nargs="+",default=[1,10,50,100,250,500])
    parser.add_argument("--progress",type=Path,help="New private directory for minute checkpoints")
    args=parser.parse_args()
    if not 1<=args.seconds<=7200 or not 1<=args.rate<=2000 or not all(1<=n<=500 for n in args.caps):
        parser.error("out of range")
    if args.progress:
        args.progress.mkdir(mode=0o700,exist_ok=False)
    for cap in args.caps:
        with tempfile.TemporaryDirectory() as d:
            print(json.dumps(dict(system=platform.platform(),cpus=os.cpu_count(),rate=args.rate,
                seconds=args.seconds,**stage(Path(d),cap,args.seconds,args.rate,args.progress))),flush=True)
