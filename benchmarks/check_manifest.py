"""Match live event manifests to a paused corpus and verify cached decoded sources."""
import argparse
import gzip
import hashlib
import json
import sqlite3
from pathlib import Path
from contextlib import closing


def verify(db, logs, cache=None):
    seen=set()
    cached=0
    total=0
    hashed=0
    for path in logs:
        with (gzip.open(path,"rt") if path.suffix==".gz" else path.open()) as stream:
            for event in map(json.loads,stream):
                if event["event"]!="filing":
                    continue
                key=event["accession"]
                if key in seen:
                    raise ValueError("Duplicate event: "+key)
                seen.add(key)
                row=db.execute("""SELECT c.ticker,f.filed,f.form,count(*) FROM filing f JOIN company c
                    ON c.cik=f.cik JOIN passage p ON p.filing=f.id WHERE f.id=? AND f.sample=0
                    GROUP BY c.ticker,f.filed,f.form""",(key,)).fetchall()
                if row!=[tuple(event[k] for k in ("ticker","filed","form","passages"))]:
                    raise ValueError("Filing mismatch: "+key)
                total+=event["passages"]
                digest=event.get("text_sha256")
                if digest:
                    if len(digest)!=64 or any(c not in "0123456789abcdef" for c in digest):
                        raise ValueError("Malformed digest")
                    hashed+=1
                    if cache and (cache/digest).exists():
                        if hashlib.sha256((cache/digest).read_bytes()).hexdigest()!=digest:
                            raise ValueError("Cache mismatch: "+key)
                        cached+=1
    if len(seen)!=db.execute("SELECT count(*) FROM filing").fetchone()[0] or total!=db.execute("SELECT count(*) FROM passage").fetchone()[0]:
        raise ValueError("Incomplete manifest")
    return dict(accessions=len(seen),passages=total,decoded_hashes=hashed,cached_verified=cached,
                unavailable_for_cache_check=hashed-cached)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("database",type=Path)
    parser.add_argument("logs",nargs="+",type=Path)
    parser.add_argument("--cache",type=Path)
    a=parser.parse_args()
    with closing(sqlite3.connect(a.database.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        print(json.dumps(verify(db,a.logs,a.cache),indent=2))
