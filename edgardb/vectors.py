"""Durable, versioned feature-hash vectors with bounded-memory exact top-k scan.

This local encoder is lexical distributional evidence, not a neural model or
an approximate nearest-neighbor index. No network requests are made.
"""
import hashlib
import heapq
import math
import re
from collections import Counter
from functools import lru_cache

DIMENSION = 256
MODEL = "signed-logtf-256-v1"
TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
SCAN_BATCH = 512
MAX_WINDOW = 10000


def numpy():
    try:
        import numpy as np
    except ImportError as exc:
        raise ValueError("Install edgardb[semantic] to use vector indexing") from exc
    return np


@lru_cache(maxsize=8192)
def _feature(term):
    digest = hashlib.blake2b(term.encode("utf-8"), digest_size=8, person=b"edgardb-v1").digest()
    number = int.from_bytes(digest, "little")
    return number % DIMENSION, 1 if number & (1 << 63) else -1


def encode(text, np):
    """Signed logarithmic term frequencies; L2 normalized float32 little-endian."""
    vector = np.zeros(DIMENSION, dtype="<f4")
    for term, count in Counter(TOKEN.findall(text.casefold())).items():
        pos, sign = _feature(term)
        vector[pos] += sign * (1 + math.log(count))
    norm = float(np.linalg.norm(vector))
    if norm:
        vector /= norm
    return vector


def sync_vectors(db, *, max_passages=10000, batch_size=256):
    """Resume missing vectors in bounded atomic write batches.

    Each batch selects and writes in one IMMEDIATE transaction so republished
    passage IDs cannot race the encoder. Requires an independent writer.
    """
    np = numpy()
    if not (1 <= batch_size <= 4096 and 1 <= max_passages <= 10_000_000):
        raise ValueError("Invalid vector batch size or passage limit")
    if db.in_transaction:
        raise ValueError("vector-sync requires an independent writer connection")
    built = 0
    cursor = 0
    while built < max_passages:
        db.execute("BEGIN IMMEDIATE")
        try:
            rows = db.execute("""SELECT p.id,p.body FROM passage p
                LEFT JOIN passage_vector v ON v.passage_id=p.id
                WHERE p.id>? AND v.passage_id IS NULL ORDER BY p.id LIMIT ?""",
                (cursor, min(batch_size, max_passages-built))).fetchall()
            db.executemany("INSERT INTO passage_vector VALUES(?,?,?)",
                           ((r["id"], MODEL, encode(r["body"], np).tobytes()) for r in rows))
            db.commit()
        except BaseException:
            db.rollback()
            raise
        built += len(rows)
        if not rows:
            break
        cursor = rows[-1]["id"]
    total, indexed = db.execute("""SELECT (SELECT count(*) FROM passage),
                                   (SELECT count(*) FROM passage_vector)""").fetchone()
    return dict(model=MODEL, built=built, indexed=indexed, total=total,
                remaining=total-indexed, complete=indexed == total)


def vector_search(db, q, where, args, join, meta, limit, offset, *, candidate_pool=False):
    """Exact cosine ranking among available stored vectors in the filtered scope."""
    np = numpy()
    if not 1 <= limit <= (512 if candidate_pool else 100) or offset < 0 or limit + offset > MAX_WINDOW:
        raise ValueError(f"Vector search requires 1 <= limit <= 100 and limit + offset <= {MAX_WINDOW}")
    query = encode(q, np)
    total = indexed = 0

    def scores():
        nonlocal total, indexed
        cursor = db.execute("SELECT p.id,c.ticker,v.embedding"+join+
                            " JOIN passage_vector v ON v.passage_id=p.id "+where,
                            args)
        while batch := cursor.fetchmany(SCAN_BATCH):
            matrix = np.frombuffer(b"".join(row["embedding"] for row in batch), dtype="<f4").reshape(-1, DIMENSION)
            indexed += len(batch)
            for row, score in zip(batch, matrix @ query):
                if score > 0:
                    total += 1
                    yield float(score), row["id"], row["ticker"]

    best = heapq.nsmallest(limit+offset, scores(), key=lambda x:(-x[0], x[1], x[2]))
    eligible = db.execute("SELECT count(*)"+join+where, args).fetchone()[0]
    # Fetch metadata only for page winners in the same SQLite snapshot.
    items = []
    page = best[offset:offset+limit]
    if page:
        ids = list(dict.fromkeys(x[1] for x in page))
        rows = db.execute("SELECT "+meta+",substr(p.body,1,400) excerpt"+join+
                          " WHERE p.id IN ("+",".join("?" for _ in ids)+")", ids)
        by_key = {(r["passage_id"], r["ticker"]):dict(r) for r in rows}
        for score, pid, ticker in page:
            row = by_key[pid,ticker]
            row["score"] = score
            items.append(row)
    return items, total, dict(scope="persistent_vectors", approximate=indexed != eligible,
        model=MODEL, dimension=DIMENSION, indexed=indexed, eligible=eligible,
        candidates=indexed, candidate_limit=indexed, lexical_candidates=0)
