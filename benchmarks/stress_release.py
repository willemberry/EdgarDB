"""Bounded synthetic mixed-workload stress with a writer, snapshots and audit."""
import argparse
import json
import platform
import resource
import sqlite3
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, nullcontext
from pathlib import Path

from edgardb.admission import ReadAdmission
from edgardb.finance import statements
from edgardb.operations import compact_index, create_snapshot, verify_snapshot
from edgardb.research import search
from edgardb.sec import demo
from edgardb.store import audit_index, connect, save
from edgardb.vectors import sync_vectors

TOPICS = ("debt liquidity", "tariff supply", "risk cybersecurity", "operating margin")


def rss_kib():
    # Current Linux process RSS, not high-water mark. Other platforms retain
    # the portable process high-water mark in the run summary.
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    except (OSError,ValueError):
        pass
    return None


def percentile(values,p):
    values = sorted(values)
    return round(values[min(len(values)-1, int((len(values)-1)*p))],3) if values else None


def run(path, levels, seconds, slots=0):
    with closing(connect(path)) as db:
        demo(db)
        with db:
            db.executemany("INSERT INTO company(ticker,cik,name) VALUES(?,?,?)",
                           [(f"SYN{i}",900000+i,f"Synthetic {i}") for i in range(20)])
        for i in range(100):
            save(db,900000+i%20,f"synthetic-{i}","10-K","2025-01-01","","synthetic",
                 [("Risk",f"{TOPICS[j%4]} audited item {j}") for j in range(100)])
        initial = sync_vectors(db)
        if not initial["complete"]:
            sync_vectors(db,max_passages=100000)
    # Each level starts from the same committed seed, not the preceding
    # level's growing corpus.
    seed = path.with_suffix(".seed.db")
    with closing(connect(path)) as db, closing(sqlite3.connect(seed)) as target:
        db.backup(target)
    reports = []
    for readers in levels:
        stage = path.with_name(f"stage-{readers}.db")
        with closing(sqlite3.connect(seed)) as source, closing(sqlite3.connect(stage)) as target:
            source.backup(target)
        gate = ReadAdmission(slots, max_waiters=250) if slots else None
        stop = threading.Event()
        ready = threading.Event()
        barrier = threading.Barrier(readers+1, action=ready.set)
        failures = []
        timings = []
        writes = []
        wal = []
        writer_ops = []
        def reader(i):
            values = []
            with closing(connect(stage)) as db:
                barrier.wait()
                j = 0
                while not stop.is_set():
                    start = time.perf_counter()
                    mode = ("ranked","fusion","vector","financials")[(i+j)%4]
                    try:
                        with (gate.slot() if gate else nullcontext(True)) as granted:
                            if not granted:
                                raise RuntimeError("Read admission rejected")
                            admitted = time.perf_counter()
                            if mode=="financials":
                                result = statements(db,320193,as_of="2025-12-31")
                                if not result:
                                    raise AssertionError("Expected demo financial observations")
                                for row in result:
                                    for sources in row["sources"].values():
                                        if any(s["filed"]>"2025-12-31" for s in sources):
                                            raise AssertionError("Future observation")
                            else:
                                ticker = f"SYN{(i+j)%20}"
                                result = search(db,TOPICS[(i+j)%4],mode=mode,ticker=ticker,limit=5)
                                if not result["items"] or any(r["ticker"]!=ticker for r in result["items"]):
                                    raise AssertionError("Filter isolation or empty expected hit")
                            values.append((mode,(time.perf_counter()-start)*1000,(admitted-start)*1000))
                    except Exception as exc:
                        failures.append(f"{mode}: {type(exc).__name__}: {exc}")
                    j += 1
            return values
        def writer():
            with closing(connect(stage)) as db:
                barrier.wait()
                i = 0
                while not stop.is_set():
                    start = time.perf_counter()
                    try:
                        save(db,900000,f"writer-{readers}-{i}","8-K","2026-01-01","","synthetic",
                             [("Other","unrelated writer text")]*10)
                        sync_vectors(db,max_passages=100,batch_size=32)
                        if i%5==0:
                            compact_index(db,merge_pages=16,vacuum_pages=0)
                            writer_ops.append("compact")
                        if i==0:
                            dest=path.parent/f"snap-{readers}"
                            create_snapshot(db,dest)
                            verify_snapshot(dest)
                            writer_ops.append("verified_snapshot")
                        writes.append((time.perf_counter()-start)*1000)
                        journal = Path(str(stage)+"-wal")
                        wal.append(journal.stat().st_size if journal.exists() else 0)
                    except Exception as exc:
                        failures.append(f"writer: {type(exc).__name__}: {exc}")
                    i += 1
                    stop.wait(.1)
        with ThreadPoolExecutor(max_workers=readers+1) as pool:
            started = time.perf_counter()
            pending = [pool.submit(reader,i) for i in range(readers)]
            write = pool.submit(writer)
            if not ready.wait(30):
                stop.set()
                barrier.abort()
                raise RuntimeError("Reader startup timed out")
            started=time.perf_counter()
            cpu_start=time.process_time()
            rss_samples=[rss_kib()]
            deadline=started+seconds
            while time.perf_counter()<deadline:
                time.sleep(min(1,max(0,deadline-time.perf_counter())))
                rss_samples.append(rss_kib())
            stop.set()
            counts=[]
            for task in pending:
                samples=task.result()
                counts.append(len(samples))
                timings.extend(samples)
            write.result()
            elapsed=time.perf_counter()-started
            cpu_seconds=time.process_time()-cpu_start
        with closing(connect(stage)) as db:
            integrity=audit_index(db)
            coverage=db.execute("SELECT (SELECT count(*) FROM passage_vector),(SELECT count(*) FROM passage)").fetchone()
        current_rss=rss_kib()
        per_mode={}
        for mode in ("ranked","fusion","vector","financials"):
            vals=[ms for m,ms,_ in timings if m==mode]
            per_mode[mode]=dict(count=len(vals),p50_ms=percentile(vals,.5),p95_ms=percentile(vals,.95),p99_ms=percentile(vals,.99))
        reports.append(dict(readers=readers,wall_seconds=round(elapsed,3),read_queries=len(timings),
            queries_per_second=round(len(timings)/elapsed,3),per_mode=per_mode,writer_batches=len(writes),
            queue_p95_ms=percentile([wait for _,_,wait in timings],.95),min_reads_per_reader=min(counts),cpu_seconds=round(cpu_seconds,3),
            rss_start_kib=rss_samples[0],rss_end_kib=current_rss,rss_peak_sample_kib=max((n for n in rss_samples if n is not None),default=None),
            database_bytes=stage.stat().st_size,
            writer_p95_ms=percentile(writes,.95),maintenance=writer_ops,
            max_sampled_wal_bytes=max(wal,default=0),errors=len(failures),error_examples=failures[:10],
            integrity=integrity["ok"],vector_coverage=list(coverage)))
        print(f"Completed {readers} readers: {len(timings)} queries, {len(failures)} errors",file=__import__("sys").stderr,flush=True)
    return dict(dataset="10,000 generated passages + bundled demo data; not SEC ingestion",
                target_seconds_per_level=seconds,read_slots=slots,python=platform.python_version(),sqlite=sqlite3.sqlite_version,
                platform=platform.platform(),peak_rss_platform_units=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                levels=reports)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--readers",type=int,nargs="+",default=[1,10,25,50,100])
    p.add_argument("--seconds",type=float,default=15)
    p.add_argument("--slots",type=int,default=0,help="0 = unlimited; otherwise FIFO concurrent read slots")
    a=p.parse_args()
    if not all(1<=n<=250 for n in a.readers) or len(set(a.readers))!=len(a.readers) or not 1<=a.seconds<=1800 or not 0<=a.slots<=64:
        p.error("Invalid bounded workload configuration")
    with tempfile.TemporaryDirectory() as root:
        print(json.dumps(run(Path(root)/"stress.db",a.readers,a.seconds,a.slots),indent=2))


if __name__=="__main__":
    main()
