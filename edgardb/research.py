"""Passage retrieval and section-local sequence alignment."""
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from itertools import zip_longest

from .finance import statements
from .store import clean, read_snapshot

JOIN = """ FROM passage p JOIN filing f ON p.filing=f.id
           JOIN company c ON c.cik=f.cik """
META = "p.id AS passage_id,p.section,f.id,f.form,f.filed,f.report,f.url,f.sample,c.ticker,c.name"
TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
CANDIDATE_LIMIT = 256
MAX_FILING_PASSAGES = 15000
MAX_FILING_CHARS = 8000000
MAX_ALIGNMENT_PAIRS = 3000000
MAX_WORD_PAIRS = 10000000


def right_basis(matrix, rank, np):
    """Exact SVD for small matrices; seeded randomized range finder otherwise."""
    rank = min(rank, *matrix.shape)
    width = min(rank + 16, *matrix.shape)
    if width == min(matrix.shape):
        return np.linalg.svd(matrix, full_matrices=False)[2][:rank]
    rng = np.random.default_rng(0)
    q, _ = np.linalg.qr(matrix @ rng.standard_normal((matrix.shape[1], width)), mode="reduced")
    # A power iteration improves separation of the leading singular subspace.
    z, _ = np.linalg.qr(matrix.T @ q, mode="reduced")
    q, _ = np.linalg.qr(matrix @ z, mode="reduced")
    _, _, vt = np.linalg.svd(q.T @ matrix, full_matrices=False)
    return vt[:rank]


def latent(rows, query):
    """Fit truncated TF-IDF SVD on a bounded research subset."""
    try:
        import numpy as np
    except ImportError as exc:
        raise ValueError("Install edgardb[semantic] to enable LSA") from exc
    if not rows:
        return []
    texts = [Counter(TOKEN.findall(r["body"].lower())) for r in rows]
    df = Counter(word for terms in texts for word in terms if len(word) > 2)
    vocab = {word:i for i, (word, _) in enumerate(df.most_common(1024))}
    if not vocab:
        return []
    matrix = np.zeros((len(rows)+1, len(vocab)))
    for i, terms in enumerate(texts+[Counter(TOKEN.findall(query.lower()))]):
        for word, n in terms.items():
            if word in vocab:
                matrix[i, vocab[word]] = (1+np.log(n))*(1+np.log((1+len(rows))/(1+df[word])))
    vt = right_basis(matrix[:-1], min(64, max(2, len(rows)//2)), np)
    z = matrix @ vt.T
    z /= np.maximum(np.linalg.norm(z, axis=1, keepdims=True), 1e-10)
    scores = z[:-1] @ z[-1]
    return [(dict(r), float(score)) for r, score in zip(rows, scores) if score > 0.05]


def _fts_rows(db, where, args, expr, limit, offset=0, body=False):
    sql = JOIN+" JOIN corpus ON corpus.rowid=p.id "+where+" AND corpus MATCH ?"
    text = "p.body," if body else ""
    fields = META+","+text+"snippet(corpus,1,'','',' … ',40) excerpt,-bm25(corpus,2,1) score "
    return [dict(x) for x in db.execute("SELECT "+fields+sql+
            " ORDER BY score DESC,p.id,c.ticker LIMIT ? OFFSET ?", [*args, expr, limit, offset])]


def _key(row):
    return row["passage_id"], row["ticker"]


def _semantic_pool(db, where, args, expr, terms):
    """Exhaust small scopes; otherwise retrieve a bounded, filter-aware FTS pool."""
    pool = [dict(r) for r in db.execute(
        "SELECT "+META+",p.body"+JOIN+where+" ORDER BY p.id,c.ticker LIMIT ?",
        [*args, CANDIDATE_LIMIT+1])]
    if len(pool) <= CANDIDATE_LIMIT:
        return pool, "full_scope", None
    strict = _fts_rows(db, where, args, expr, CANDIDATE_LIMIT, body=True)
    # Exact conjunctive hits get admission priority. Disjunctive retrieval
    # adds partially matching passages from which LSA can learn associations.
    broad = " OR ".join('"'+term+'"' for term in dict.fromkeys(terms))
    slots = {_key(row): row for row in strict}
    if len(slots) < CANDIDATE_LIMIT:
        for row in _fts_rows(db, where, args, broad, CANDIDATE_LIMIT, body=True):
            slots.setdefault(_key(row), row)
            if len(slots) == CANDIDATE_LIMIT:
                break
    return list(slots.values()), "fts_candidates", strict


def fuse_rankings(lexical, dense, weight, k=60):
    """Weighted reciprocal rank fusion; IDs are deduplicated across channels.

    Raw scores are not comparable. Keep deterministic tie-breaking, rank
    provenance, and the original excerpt from BM25 when available.
    """
    merged = {}
    for channel, rows, share in (("lexical", lexical, weight), ("dense", dense, 1-weight)):
        if not share:
            continue
        seen = set()
        for rank, source in enumerate(rows, 1):
            key = _key(source)
            if key in seen:
                continue
            seen.add(key)
            if key not in merged:
                merged[key] = dict(source, score=0.0, ranks={})
            row = merged[key]
            row["score"] += share/(k+rank)
            row["ranks"][channel] = rank
    return sorted(merged.values(), key=lambda row:(-row["score"], *_key(row)))


def search(db, q, limit=20, offset=0, mode="lexical", weight=None, pool=50, **filters):
    if not isinstance(q, str) or len(q)>256 or not 1<=limit<=100 or not 0<=offset<=1000000:
        raise ValueError("Invalid search size or pagination")
    if mode == "fusion":
        q = clean(q)
    terms = TOKEN.findall(q)
    if not terms or len(terms) > 32 or q.count('"')%2:
        raise ValueError("Use 1–32 words and balanced quotes")
    if mode not in {"lexical", "semantic", "hybrid", "vector", "ranked", "fusion"}:
        raise ValueError("Invalid search mode")
    if mode != "lexical" and '"' in q:
        raise ValueError("Use lexical mode for quoted phrases")
    if weight is None:
        weight = 0.97 if mode == "fusion" else 0.6
    if not 1 <= pool <= 512:
        raise ValueError("Pool must be between 1 and 512")
    if mode == "fusion" and (offset < 0 or not 1 <= limit <= 100):
        raise ValueError("Fusion requires offset >= 0 and 1 <= limit <= 100")
    if not 0 <= weight <= 1:
        raise ValueError("Weight must be between zero and one")
    parts = [TOKEN.findall(x) for x in re.findall(r'"[^"]+"|[^\s"]+', q)]
    expr = " AND ".join('"'+ " ".join(x)+'"' for x in parts if x)
    if mode in {"ranked", "fusion"}:
        expr = " OR ".join('"'+term+'"' for term in dict.fromkeys(terms))
    clauses, args = [], []
    for field, sql in (("ticker", "c.ticker=?"), ("company", "instr(lower(c.name),lower(?))>0"),
                      ("form", "f.form=?"), ("section", "instr(lower(p.section),lower(?))>0"),
                      ("start", "f.filed>=?"), ("end", "f.filed<=?")):
        if filters.get(field):
            clauses.append(sql)
            args.append(filters[field])
    where = " WHERE "+" AND ".join(clauses or ["1"])
    retrieval = None
    with read_snapshot(db):
        if mode == "vector":
            from .vectors import vector_search
            rows, total, retrieval = vector_search(db, q, where, args, JOIN, META, limit, offset)
        elif mode == "fusion":
            from .vectors import vector_search
            lexical = _fts_rows(db, where, args, expr, pool) if weight else []
            dense, _, vector_info = vector_search(db, q, where, args, JOIN, META, pool, 0,
                                                  candidate_pool=True) if weight < 1 else ([], 0, None)
            united = fuse_rankings(lexical, dense, weight)
            total = len(united)
            rows = united[offset:offset+limit]
            retrieval = dict(scope="independent_rrf", approximate=True, candidate_limit=pool,
                             candidates=total, lexical_candidates=len(lexical), dense_candidates=len(dense),
                             overlap=len({_key(r) for r in lexical} & {_key(r) for r in dense}),
                             weight=weight, rrf_k=60, vector=vector_info)
        elif mode in {"lexical", "ranked"}:
            sql = JOIN+" JOIN corpus ON corpus.rowid=p.id "+where+" AND corpus MATCH ?"
            total = db.execute("SELECT count(*)"+sql, args+[expr]).fetchone()[0]
            rows = _fts_rows(db, where, args, expr, limit, offset)
        else:
            candidates, scope, strict = _semantic_pool(db, where, args, expr, terms)
            if mode == "hybrid" and weight > 0:
                if strict is None:
                    lexical = _fts_rows(db, where, args, expr, CANDIDATE_LIMIT)
                else:
                    # Reuse the first-stage conjunctive ranking, without exposing raw bodies.
                    lexical = [{k: v for k, v in row.items() if k != "body"} for row in strict]
            else:
                lexical = []
    # Release the SQLite snapshot before the numerical stage: a long SVD
    # must not pin WAL pages or block checkpointing on a busy index.
    if mode in {"semantic", "hybrid"}:
        ranked = sorted(latent(candidates, q), key=lambda x:(-x[1], *_key(x[0]))) if mode == "semantic" or weight < 1 else []
        combined = {}
        for rank, (r, score) in enumerate(ranked, 1):
            r["score"] = score if mode == "semantic" else (1-weight)/(60+rank)
            r["excerpt"] = r.pop("body")[:400]
            combined[_key(r)] = r
        for rank, r in enumerate(lexical, 1):
            key = _key(r)
            r["score"] = weight/(60+rank)+combined.get(key, {}).get("score", 0)
            combined[key] = r
        rows = sorted((r for r in combined.values() if r["score"] > 0),
                      key=lambda r:(-r["score"], *_key(r)))
        total = len(rows)
        rows = rows[offset:offset+limit]
        retrieval = dict(scope=scope, candidate_limit=CANDIDATE_LIMIT,
                         candidates=len(candidates), lexical_candidates=len(lexical),
                         approximate=scope != "full_scope")
    mark = re.compile("|".join(map(re.escape, sorted(set(terms), key=len, reverse=True))), re.I)
    for row in rows:
        row["highlights"] = [list(m.span()) for m in mark.finditer(row["excerpt"])]
    result = dict(total=total, items=rows, offset=offset, limit=limit, mode=mode)
    if retrieval is not None:
        result["retrieval"] = retrieval
    return result


def sections(db, accession):
    with read_snapshot(db):
        return _sections(db, accession)


def _sections(db, accession):
    count, chars = db.execute("SELECT count(*),coalesce(sum(length(body)),0) FROM passage WHERE filing=?", (accession,)).fetchone()
    if count > MAX_FILING_PASSAGES or chars > MAX_FILING_CHARS:
        raise ValueError("Filing exceeds interactive reader budget; use passage search")
    result = defaultdict(list)
    for row in db.execute("SELECT id,section,body FROM passage WHERE filing=? ORDER BY id", (accession,)):
        result[row["section"]].append(dict(id=row["id"], text=row["body"]))
    return dict(result)


def canonical(text):
    return re.sub(r"\s+", " ", clean(text).casefold()).rstrip(".")


def align(old, new, budget=None):
    if budget is None:
        budget = [MAX_ALIGNMENT_PAIRS, MAX_WORD_PAIRS]
    budget[0] -= len(old)*len(new)
    if budget[0] < 0:
        raise ValueError("Comparison exceeds passage alignment budget; use passage search")
    left, right = [canonical(s) for s in old], [canonical(s) for s in new]
    for tag, i, j, k, l in SequenceMatcher(None, left, right, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        for a, b in zip_longest(old[i:j], new[k:l], fillvalue=""):
            words_a, words_b = a.split(), b.split()
            budget[1] -= len(words_a)*len(words_b)
            if budget[1] < 0:
                raise ValueError("Comparison exceeds word alignment budget; use passage search")
            edits = SequenceMatcher(None, words_a, words_b).get_opcodes()
            yield dict(kind="added" if not a else "removed" if not b else "changed",
                       before=[[" ".join(words_a[u:v]), t != "equal"] for t, u, v, _, _ in edits if u < v],
                       after=[[" ".join(words_b[u:v]), t != "equal"] for t, _, _, u, v in edits if u < v])


def compare(db, a, b, currency="USD"):
    with read_snapshot(db):
        return _compare(db, a, b, currency)


def _compare(db, a, b, currency):
    if a == b:
        raise ValueError("Select two different filings")
    old, new = [db.execute("SELECT * FROM filing WHERE id=?", (key,)).fetchone() for key in (a, b)]
    if not old or not new:
        raise LookupError("Unknown filing")
    if old["cik"] != new["cik"] or old["form"].removesuffix("/A") != new["form"].removesuffix("/A"):
        raise ValueError("Select filings from the same issuer and form family")
    x, y = sections(db, a), sections(db, b)
    changes = {}
    budget = [MAX_ALIGNMENT_PAIRS, MAX_WORD_PAIRS]
    for name in dict.fromkeys([*x, *y]):
        changes[name] = list(align(*[[r["text"] for r in group.get(name, [])] for group in (x, y)], budget=budget))
    def snapshot(f):
        period = "quarterly" if f["form"].startswith("10-Q") else "annual"
        rows = statements(db, f["cik"], period, 100, f["filed"], currency)
        return next((r for r in rows if r["end"] == f["report"]), None)
    return dict(before=dict(old), after=dict(new), changes=changes, financials=[snapshot(old), snapshot(new)])
