"""Controlled synthetic memory ablation. Run each variant in a fresh process."""
import argparse
import gc
import json
import tempfile
import time
import tracemalloc
from contextlib import closing
from pathlib import Path

from benchmarks.stress_release import rss_kib, TOPICS
from edgardb.store import connect, save, audit_index
from edgardb.vectors import sync_vectors
from edgardb.research import search


def run(path, connections, grow, retain, cache, mode, rounds):
    trace=[]
    samples=[]
    with closing(connect(path)) as db:
        db.execute("INSERT INTO company(ticker,cik,name) VALUES('SYN',1,'Synthetic')")
        db.commit()
        for i in range(100):
            save(db,1,str(i),"10-K","2025-01-01","","fixture",
                 [("Risk",f"{TOPICS[j%4]} {j}") for j in range(100)])
        sync_vectors(db,max_passages=100000)
        search(db,TOPICS[0],mode=mode,limit=5)
        tracemalloc.start()

        def sample(label):
            gc.collect()
            n=db.execute("SELECT count(*) FROM passage").fetchone()[0]
            rss=rss_kib()
            trace.append(dict(stage=label,passages=n,rss_kib=rss,heap_bytes=tracemalloc.get_traced_memory()[0],
                db_pages=db.execute("PRAGMA page_count").fetchone()[0],rss_bytes_per_passage=round(rss*1024/n,1)))
        sample("base")
        readers=[connect(path) for _ in range(connections)]
        try:
            for reader in readers:
                reader.execute(f"PRAGMA cache_size=-{cache}")
            sample("opened")
            for epoch in range(rounds):
                if grow:
                    save(db,1,f"new{epoch}","8-K","2025-01-01","","fixture",[("Risk","debt")] * 500)
                    sync_vectors(db,max_passages=1000)
                for j in range(100):
                    start=time.perf_counter()
                    result=search(readers[j%connections],TOPICS[j%4],mode=mode,limit=5)
                    if not result["items"]:
                        raise RuntimeError("Missing hits")
                    if retain:
                        samples.append((mode,time.perf_counter()-start,start))
                sample(epoch)
        finally:
            for reader in readers:
                reader.close()
        sample("closed")
        samples.clear()
        sample("released")
        tracemalloc.stop()
        return dict(trace=trace,integrity=audit_index(db)["ok"],
                    warm_delta_kib_per_connection=(trace[2]["rss_kib"]-trace[0]["rss_kib"])/connections)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--connections",type=int,choices=[1,10,100],default=10)
    p.add_argument("--grow",action="store_true")
    p.add_argument("--retain",action="store_true")
    p.add_argument("--cache",type=int,choices=[128,2048],default=2048)
    p.add_argument("--mode",choices=["ranked","vector"],default="ranked")
    p.add_argument("--rounds",type=int,default=8,choices=range(1,101))
    options=vars(p.parse_args())
    with tempfile.TemporaryDirectory() as folder:
        print(json.dumps(dict(options=options,**run(Path(folder)/"test.db",**options))))
