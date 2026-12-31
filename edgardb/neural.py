"""Optional, offline MiniLM + FAISS HNSW over a verified immutable snapshot.

No downloads occur here. Only load trusted locally generated FAISS files:
a checksum detects accidental corruption, not a malicious replacement.
"""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from threading import Lock

from .operations import DB_NAME, sha256_file, verify_snapshot
from .store import connect
from .research import JOIN, META

MODEL = "all-MiniLM-L6-v2:1110a243fdf4706b3f48f1d95db1a4f5529b4d41:quint8-avx2:mean128"
DIM = 384
FILES = {"model.onnx":"b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21",
         "tokenizer.json":"be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037"}


def dependencies():
    try:
        import faiss
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer
    except ImportError as exc:
        raise ValueError("Install edgardb[neural] for optional neural indexing") from exc
    return np, faiss, ort, Tokenizer


class Encoder:
    def __init__(self, directory):
        self.np,_,ort,Tokenizer = dependencies()
        path=Path(directory)
        for name,digest in FILES.items():
            if sha256_file(path/name)!=digest:
                raise ValueError(f"Model file checksum mismatch: {name}")
        self.tokenizer=Tokenizer.from_file(str(path/"tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=128)
        self.tokenizer.enable_padding(pad_id=0,pad_token="[PAD]")
        # The local embedding path never needs external telemetry.
        ort.disable_telemetry_events()
        options=ort.SessionOptions()
        options.intra_op_num_threads=2
        options.inter_op_num_threads=1
        self.session=ort.InferenceSession(str(path/"model.onnx"),sess_options=options,
                                          providers=["CPUExecutionProvider"])

    def encode(self,texts):
        np=self.np
        encoded=self.tokenizer.encode_batch(list(texts))
        mask=np.array([t.attention_mask for t in encoded],dtype=np.int64)
        hidden=self.session.run(["last_hidden_state"],dict(
            input_ids=np.array([t.ids for t in encoded],dtype=np.int64),attention_mask=mask,
            token_type_ids=np.array([t.type_ids for t in encoded],dtype=np.int64)))[0]
        pooled=(hidden*mask[:,:,None]).sum(axis=1)/np.maximum(mask.sum(axis=1)[:,None],1)
        pooled/=np.maximum(np.linalg.norm(pooled,axis=1,keepdims=True),1e-12)
        return np.ascontiguousarray(pooled,dtype="<f4")


def staging(path, identity):
    db=sqlite3.connect(path)
    try:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS metadata(identity TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS embedding(id INTEGER PRIMARY KEY, vector BLOB NOT NULL CHECK(length(vector)=1536))")
            row=db.execute("SELECT identity FROM metadata").fetchone()
            if row and json.loads(row[0])!=identity:
                raise ValueError("Staging belongs to a different snapshot or model")
            if not row:
                db.execute("INSERT INTO metadata VALUES(?)",(json.dumps(identity),))
        return db
    except BaseException:
        db.close()
        raise


def build(snapshot, destination, encoder, *, batch_size=32, max_new=None):
    """Resume committed embedding batches; publish only after full coverage.

    Requires a single builder for each destination. A partial directory is
    intentionally retained after interruption. Use a new destination for
    a new source vintage; never query staging artifacts.
    """
    np,faiss,_,_=dependencies()
    if not 1<=batch_size<=256 or max_new is not None and max_new<1:
        raise ValueError("Invalid batch budget")
    snap=Path(snapshot).resolve()
    dest=Path(destination).resolve()
    source=verify_snapshot(snap)
    identity=dict(model=MODEL,dimension=DIM,snapshot_sha256=source["sha256"],count=source["counts"]["passage"])
    if not identity["count"]:
        raise ValueError("Cannot build an empty ANN index")
    if dest.exists():
        raise FileExistsError(dest)
    partial=dest.with_name(dest.name+".partial")
    partial.mkdir(parents=True,exist_ok=True)
    vecpath=partial/"embeddings.sqlite"
    new=0
    with closing(staging(vecpath,identity)) as vectors, closing(connect(snap/DB_NAME,readonly=True)) as db:
        # A prefix is durable because the source is immutable. Verify its IDs
        # before proceeding; a gap or foreign ID is not silently accepted.
        existing=iter(vectors.execute("SELECT id FROM embedding ORDER BY id"))
        last=None
        for (pid,) in existing:
            source_id=db.execute("SELECT id FROM passage WHERE id>? ORDER BY id LIMIT 1",
                                 (last if last is not None else -9223372036854775808,)).fetchone()
            if source_id is None or source_id[0]!=pid:
                raise ValueError("Staging embedding coverage is inconsistent")
            last=pid
        while max_new is None or new<max_new:
            size=batch_size if max_new is None else min(batch_size,max_new-new)
            batch=db.execute("SELECT id,body FROM passage WHERE id>? ORDER BY id LIMIT ?",
                             (last if last is not None else -9223372036854775808,size)).fetchall()
            if not batch:
                break
            matrix=encoder.encode([r["body"] for r in batch])
            if matrix.shape!=(len(batch),DIM) or not np.isfinite(matrix).all():
                raise ValueError("Invalid encoder output")
            with vectors:
                vectors.executemany("INSERT INTO embedding VALUES(?,?)",
                                    [(r["id"],v.tobytes()) for r,v in zip(batch,matrix)])
            last=batch[-1]["id"]
            new+=len(batch)
        count=vectors.execute("SELECT count(*) FROM embedding").fetchone()[0]
        if count!=identity["count"]:
            return dict(complete=False,new=new,indexed=count,total=identity["count"])
        if vectors.execute("PRAGMA quick_check").fetchone()[0]!="ok":
            raise ValueError("Embedding database failed integrity check")
        # HNSW graph is rebuilt from durable embeddings, not from an interrupted
        # serialized graph. Build memory is O(N*d + N*M).
        faiss.omp_set_num_threads(1)
        graph=faiss.IndexHNSWFlat(DIM,32,faiss.METRIC_INNER_PRODUCT)
        graph.hnsw.efConstruction=120
        index=faiss.IndexIDMap2(graph)
        cursor=vectors.execute("SELECT id,vector FROM embedding ORDER BY id")
        while rows:=cursor.fetchmany(256):
            mat=np.frombuffer(b"".join(r[1] for r in rows),dtype="<f4").reshape(-1,DIM)
            index.add_with_ids(mat,np.array([r[0] for r in rows],dtype=np.int64))
        faiss.write_index(index,str(partial/"index.faiss"))
        if index.ntotal!=identity["count"]:
            raise RuntimeError("Index coverage mismatch")
    if verify_snapshot(snap)["sha256"]!=identity["snapshot_sha256"]:
        raise ValueError("Source snapshot changed while indexing")
    manifest=dict(identity,format="edgardb-neural-snapshot-v1",files={
        name:sha256_file(partial/name) for name in ("embeddings.sqlite","index.faiss")})
    (partial/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
    # Same-filesystem rename publishes all three files together. This is
    # process-interruption atomicity, not a promise about sudden power loss.
    if dest.exists():
        raise FileExistsError(dest)
    partial.rename(dest)
    return dict(complete=True,new=new,indexed=count,total=count)


class NeuralIndex:
    def __init__(self,snapshot,directory,encoder):
        self.np,self.faiss,_,_=dependencies()
        self.encoder=encoder
        self.snapshot=Path(snapshot).resolve()
        self.directory=Path(directory).resolve()
        source=verify_snapshot(self.snapshot)
        self.manifest=json.loads((self.directory/"manifest.json").read_text(encoding="utf-8"))
        if (self.manifest.get("format")!="edgardb-neural-snapshot-v1" or
                self.manifest.get("model")!=MODEL or self.manifest.get("dimension")!=DIM or
                self.manifest.get("count")!=source["counts"]["passage"] or
                self.manifest.get("snapshot_sha256")!=source["sha256"]):
            raise ValueError("Snapshot/model identity mismatch")
        for name in ("embeddings.sqlite","index.faiss"):
            if sha256_file(self.directory/name)!=self.manifest["files"].get(name):
                raise ValueError("Neural artifact checksum mismatch")
        self.index=self.faiss.read_index(str(self.directory/"index.faiss"))
        if self.index.ntotal!=self.manifest["count"] or self.index.d!=DIM:
            raise ValueError("ANN index coverage/dimension mismatch")
        self.graph=self.faiss.downcast_index(self.index.index)
        self.search_lock=Lock()

    def rank(self,query,*,limit=10,ef=64,exact=False,ticker=None,form=None,end=None):
        if not isinstance(query,str) or not query.strip() or len(query)>4096:
            raise ValueError("Invalid neural query length")
        if not 1<=limit<=100 or not 1<=ef<=1024:
            raise ValueError("Invalid neural search window")
        np=self.np
        q=self.encoder.encode([query])
        filters=[];params=[]
        for value,clause in ((ticker,"c.ticker=?"),(form,"f.form=?"),(end,"f.filed<=?")):
            if value:
                filters.append(clause);params.append(value)
        where=" WHERE "+" AND ".join(filters) if filters else ""
        # Under filters use an exact oracle rather than post-filtering ANN
        # candidates and silently missing eligible passages.
        with closing(connect(self.snapshot/DB_NAME,readonly=True)) as db:
            if exact or filters:
                allowed=None
                if filters:
                    allowed={r[0] for r in db.execute("SELECT DISTINCT p.id"+JOIN+where,params)}
                scored=[]
                with closing(sqlite3.connect((self.directory/"embeddings.sqlite").as_uri()+"?mode=ro",uri=True)) as vec:
                    cursor=vec.execute("SELECT id,vector FROM embedding ORDER BY id")
                    while rows:=cursor.fetchmany(512):
                        mat=np.frombuffer(b"".join(r[1] for r in rows),dtype="<f4").reshape(-1,DIM)
                        scored.extend((float(score),r[0]) for score,r in zip(mat@q[0],rows)
                                      if allowed is None or r[0] in allowed)
                        scored=sorted(scored,key=lambda s:(-s[0],s[1]))[:limit]
                algorithm="exact"
            else:
                with self.search_lock:
                    self.graph.hnsw.efSearch=max(ef,limit)
                    scores,ids=self.index.search(q,limit)
                scored=[(float(s),int(i)) for s,i in zip(scores[0],ids[0]) if i!=-1]
                algorithm="hnsw"
            result=[]
            for score,pid in scored:
                # Deterministic issuer alias selection; with a ticker filter it
                # is the requested ticker. Passage IDs, not aliases, rank.
                clause=where+(" AND " if where else " WHERE ")+"p.id=?"
                row=db.execute("SELECT "+META+",substr(p.body,1,400) excerpt"+JOIN+clause+" ORDER BY c.ticker LIMIT 1",
                               [*params,pid]).fetchone()
                if row:
                    result.append(dict(row,score=score))
            return dict(model=MODEL,algorithm=algorithm,coverage=self.manifest["count"],
                        ef_search=max(ef,limit) if algorithm=="hnsw" else None,items=result)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",type=Path,required=True)
    parser.add_argument("--snapshot",type=Path,required=True)
    parser.add_argument("--index",type=Path,required=True)
    sub=parser.add_subparsers(dest="command",required=True)
    b=sub.add_parser("build")
    b.add_argument("--max-new",type=int)
    b.add_argument("--batch-size",type=int,default=32)
    q=sub.add_parser("search")
    q.add_argument("query")
    q.add_argument("--exact",action="store_true")
    q.add_argument("--ticker")
    q.add_argument("--form")
    q.add_argument("--end")
    q.add_argument("--ef",type=int,default=64)
    q.add_argument("--limit",type=int,default=10)
    args=vars(parser.parse_args())
    encoder=Encoder(args.pop("model"))
    snapshot=args.pop("snapshot")
    index=args.pop("index")
    command=args.pop("command")
    result=build(snapshot,index,encoder,**args) if command=="build" else NeuralIndex(snapshot,index,encoder).rank(**args)
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    main()
