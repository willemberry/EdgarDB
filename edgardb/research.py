"""Passage retrieval and section-local sequence alignment."""
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from itertools import zip_longest

from .finance import statements
from .store import clean

JOIN = """ FROM passage p JOIN filing f ON p.filing=f.id
           JOIN company c ON c.cik=f.cik """
META = "p.id AS passage_id,p.section,f.id,f.form,f.filed,f.report,f.url,f.sample,c.ticker,c.name"
TOKEN = re.compile(r"[^\W_]+", re.UNICODE)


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
    _, _, vt = np.linalg.svd(matrix[:-1], full_matrices=False)
    z = matrix @ vt[:min(64, max(2, len(rows)//2))].T
    z /= np.maximum(np.linalg.norm(z, axis=1, keepdims=True), 1e-10)
    scores = z[:-1] @ z[-1]
    return [(dict(r), float(score)) for r, score in zip(rows, scores) if score > 0.05]


def search(db, q, limit=20, offset=0, mode="lexical", weight=0.6, **filters):
    terms = TOKEN.findall(q)
    if not terms or len(terms) > 32 or q.count('"')%2:
        raise ValueError("Use 1–32 words and balanced quotes")
    parts = [TOKEN.findall(x) for x in re.findall(r'"[^"]+"|[^\s"]+', q)]
    expr = " AND ".join('"'+ " ".join(x)+'"' for x in parts if x)
    clauses, args = [], []
    for field, sql in (("ticker", "c.ticker=?"), ("company", "instr(lower(c.name),lower(?))>0"),
                      ("form", "f.form=?"), ("section", "instr(lower(p.section),lower(?))>0"),
                      ("start", "f.filed>=?"), ("end", "f.filed<=?")):
        if filters.get(field):
            clauses.append(sql)
            args.append(filters[field])
    where = " WHERE "+" AND ".join(clauses or ["1"])
    if mode == "lexical":
        sql = JOIN+" JOIN corpus ON corpus.rowid=p.id "+where+" AND corpus MATCH ?"
        total = db.execute("SELECT count(*)"+sql, args+[expr]).fetchone()[0]
        query = "SELECT "+META+",snippet(corpus,1,'','',' … ',40) excerpt,-bm25(corpus,2,1) score "+sql
        rows = [dict(x) for x in db.execute(query+" ORDER BY score DESC,p.id,c.ticker LIMIT ? OFFSET ?",
                                             args+[expr, limit, offset])]
    else:
        if mode not in {"semantic", "hybrid"} or '"' in q:
            raise ValueError("Use lexical mode for quoted phrases")
        candidates = db.execute("SELECT "+META+",p.body"+JOIN+where+" ORDER BY p.id LIMIT 1501", args).fetchall()
        if len(candidates) > 1500:
            raise ValueError("Narrow semantic queries to 1,500 passages using filters")
        ranked = sorted(latent(candidates, q), key=lambda x:-x[1])
        combined = {}
        for rank, (r, score) in enumerate(ranked, 1):
            r["score"] = score if mode == "semantic" else (1-weight)/(60+rank)
            r["excerpt"] = r.pop("body")[:400]
            combined[r["passage_id"], r["ticker"]] = r
        if mode == "hybrid":
            for rank, r in enumerate(search(db, q, 1500, 0, **filters)["items"], 1):
                key = (r["passage_id"], r["ticker"])
                r["score"] = weight/(60+rank)+combined.get(key, {}).get("score", 0)
                combined[key] = r
        rows = sorted((r for r in combined.values() if r["score"] > 0), key=lambda x:-x["score"])
        total = len(rows)
        rows = rows[offset:offset+limit]
    mark = re.compile("|".join(map(re.escape, sorted(set(terms), key=len, reverse=True))), re.I)
    for row in rows:
        row["highlights"] = [list(m.span()) for m in mark.finditer(row["excerpt"])]
    return dict(total=total, items=rows, offset=offset, limit=limit, mode=mode)


def sections(db, accession):
    result = defaultdict(list)
    for row in db.execute("SELECT id,section,body FROM passage WHERE filing=? ORDER BY id", (accession,)):
        result[row["section"]].append(dict(id=row["id"], text=row["body"]))
    return dict(result)


def canonical(text):
    return re.sub(r"\s+", " ", clean(text).casefold()).rstrip(".")


def align(old, new):
    left, right = [canonical(s) for s in old], [canonical(s) for s in new]
    for tag, i, j, k, l in SequenceMatcher(None, left, right, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        for a, b in zip_longest(old[i:j], new[k:l], fillvalue=""):
            words_a, words_b = a.split(), b.split()
            edits = SequenceMatcher(None, words_a, words_b).get_opcodes()
            yield dict(kind="added" if not a else "removed" if not b else "changed",
                       before=[[" ".join(words_a[u:v]), t != "equal"] for t, u, v, _, _ in edits if u < v],
                       after=[[" ".join(words_b[u:v]), t != "equal"] for t, _, _, u, v in edits if u < v])


def compare(db, a, b, currency="USD"):
    if a == b:
        raise ValueError("Select two different filings")
    old, new = [db.execute("SELECT * FROM filing WHERE id=?", (key,)).fetchone() for key in (a, b)]
    if not old or not new:
        raise LookupError("Unknown filing")
    if old["cik"] != new["cik"] or old["form"].removesuffix("/A") != new["form"].removesuffix("/A"):
        raise ValueError("Select filings from the same issuer and form family")
    x, y = sections(db, a), sections(db, b)
    changes = {}
    for name in dict.fromkeys([*x, *y]):
        changes[name] = list(align(*[[r["text"] for r in group.get(name, [])] for group in (x, y)]))
    def snapshot(f):
        period = "quarterly" if f["form"].startswith("10-Q") else "annual"
        rows = statements(db, f["cik"], period, 100, f["filed"], currency)
        return next((r for r in rows if r["end"] == f["report"]), None)
    return dict(before=dict(old), after=dict(new), changes=changes, financials=[snapshot(old), snapshot(new)])
