"""One query contract for HTTP, CLI and generated OpenAPI."""
import csv
import io
import json
import os
import re
import sys
import threading
import time
from collections import defaultdict, deque
from contextlib import closing
from datetime import date
from urllib.parse import parse_qsl

from .finance import FIELDS, RATIOS, statements
from .research import search, sections, compare
from .store import connect, ROOT, ALLOWED
from .admission import ReadAdmission

BASE = "/api/v1"
PAGE = "limit offset"
FIN = "period years as_of currency format"
ROUTES = {
    "/health":"",
    "/companies":"q "+PAGE,
    "/companies/{ticker}":"",
    "/companies/{ticker}/filings":"form start end "+PAGE,
    "/companies/{ticker}/financials":FIN,
    "/companies/{ticker}/metrics":FIN,
    "/companies/{ticker}/revisions":"metric end as_of unit",
    "/filings":"form start end "+PAGE,
    "/filings/{id}":"",
    "/filings/{id}/sections":"",
    "/search":"q ticker company form section start end mode weight pool "+PAGE,
    "/compare":"a b ticker form first second currency",
}
NUMBERS = {"pool":(1, 512), "limit":(1, 100), "offset":(0, 1000000), "years":(1, 100), "first":(1900, 2200), "second":(1900, 2200)}
OPTIONS = {"mode":["lexical", "semantic", "hybrid", "vector", "ranked", "fusion"], "period":["annual", "quarterly"],
           "form":sorted(ALLOWED), "format":["json", "csv"]}
DATES = {"as_of", "start", "end"}


def schema(key):
    if key in NUMBERS:
        low, high = NUMBERS[key]
        return dict(type="integer", minimum=low, maximum=high)
    if key == "weight":
        return dict(type="number", minimum=0, maximum=1)
    if key in OPTIONS:
        return dict(type="string", enum=OPTIONS[key])
    if key in DATES:
        return dict(type="string", format="date")
    return dict(type="string", maxLength=256)


def openapi():
    paths = {}
    for path, params in ROUTES.items():
        fields = []
        for k in re.findall(r"{(\w+)}", path)+params.split():
            location = "path" if "{"+k+"}" in path else "query"
            fields.append({"name":k, "in":location, "schema":schema(k),
                           "required":location == "path" or path == "/search" and k == "q" or path.endswith("/revisions") and k!="unit"})
        responses = {str(n):{"description":t} for n, t in [(200, "Success"), (400, "Invalid query"),
                                                          (404, "Missing resource"), (429, "Request limit reached"), (500, "Internal error")]}
        for code in ("400","404","429","500"):
            responses[code]["content"] = {"application/json":{"schema":{"type":"object",
                "required":["error"],"properties":{"error":{"type":"string"}}}}}
        responses["200"]["content"]={"application/json":{"schema":{"type":"object"}}}
        if "format" in params:
            responses["200"]["content"]["text/csv"]={"schema":{"type":"string"}}
        paths[BASE+path]={"get":dict(parameters=fields, responses=responses, summary=path)}
    return {"openapi":"3.1.0", "info":{"title":"EdgarDB", "version":"1.0.0rc2"}, "paths":paths}


def validate(params, allowed):
    out = {}
    for k, v in params.items():
        if k not in allowed.split() or len(str(v)) > 256:
            raise ValueError("Invalid parameter "+k)
        if k in NUMBERS:
            v = int(v)
            low, high = NUMBERS[k]
            if not low <= v <= high:
                raise ValueError(f"{k} must be between {low} and {high}")
        if k == "weight":
            v = float(v)
            if not 0 <= v <= 1:
                raise ValueError("Weight must be between zero and one")
        if k in DATES:
            v = date.fromisoformat(v).isoformat()
        if k in OPTIONS and v not in OPTIONS[k]:
            raise ValueError("Invalid "+k)
        if k == "currency" and not re.fullmatch("[A-Z]{3}", v):
            raise ValueError("Expected three-letter currency")
        if k == "ticker":
            v = v.upper().replace(".", "-")
        out[k] = v
    if out.get("start", "") > out.get("end", "9999-12-31"):
        raise ValueError("Inverted date range")
    return out


def one(db, sql, args):
    row = db.execute(sql, args).fetchone()
    if not row:
        raise LookupError("No matching record")
    return dict(row)


def dispatch(db, path, params):
    for route, allowed in ROUTES.items():
        match = re.fullmatch(re.sub(r"{\w+}", r"([^/]+)", route), path)
        if match:
            break
    else:
        raise LookupError("Unknown endpoint")
    p = validate(params, allowed)
    if path == "/health":
        return {**one(db, """SELECT (SELECT count(*) FROM company) companies,count(*) filings,
          coalesce(sum(sample),0) samples,(SELECT count(*) FROM passage) passages,
          (SELECT count(*) FROM fact) observations FROM filing""", ()), "status":"ok"}
    if path == "/search":
        if not p.get("q"):
            raise ValueError("Missing query")
        return search(db, **p)
    if path == "/compare":
        if ("a" in p or "b" in p) and set(p).intersection({"ticker", "first", "second", "form"}):
            raise ValueError("Do not mix accession and annual comparison selectors")
        if all(k in p for k in ("ticker", "first", "second")):
            if p.get("form", "10-K") not in ("10-K", "20-F"):
                raise ValueError("For quarters use a and b accession IDs")
            for k, y in [("a", "first"), ("b", "second")]:
                p[k] = one(db, """SELECT id FROM filing JOIN company USING(cik)
                  WHERE ticker=? AND form=? AND substr(report,1,4)=? ORDER BY filed DESC LIMIT 1""",
                           (p["ticker"], p.get("form", "10-K"), str(p[y])))["id"]
        if not p.get("a") or not p.get("b"):
            raise ValueError("Supply a and b or ticker, first and second")
        return compare(db, p["a"], p["b"], p.get("currency", "USD"))
    limit, offset = p.get("limit", 20), p.get("offset", 0)

    def page(fields, sql, order, args):
        total = db.execute("SELECT count(*) "+sql, args).fetchone()[0]
        rows = db.execute("SELECT "+fields+" "+sql+" ORDER BY "+order+" LIMIT ? OFFSET ?", [*args, limit, offset])
        return dict(total=total, items=[dict(r) for r in rows], offset=offset, limit=limit)

    if route == "/companies":
        q = p.get("q", "").lower()
        return page("*", "FROM company WHERE instr(lower(name),?) OR instr(lower(ticker),?)", "ticker", [q, q])
    if route.startswith("/filings/"):
        key = match[1]
        row = one(db, "SELECT * FROM filing JOIN company USING(cik) WHERE id=? ORDER BY ticker", (key,))
        if route.endswith("/sections"):
            return dict(id=key, sections=sections(db, key))
        return row
    cond, args = ["1"], []
    if route.startswith("/companies/"):
        company = one(db, "SELECT * FROM company WHERE ticker=?", (match[1].upper().replace(".", "-"),))
        if route.endswith("}"):
            return company
        if route.endswith("/revisions"):
            from .history import revisions
            if not {"metric","end","as_of"}<=p.keys():
                raise ValueError("Supply metric, end and as_of")
            rows=revisions(db,company["cik"],**p)
            return dict(items=rows,total=len(rows),cik=company["cik"],cutoff="filing date")
        if route.endswith(("/financials", "/metrics")):
            fmt = p.pop("format", "json")
            rows = statements(db, company["cik"], **p)
            keys = RATIOS if route.endswith("/metrics") else FIELDS+RATIOS
            for row in rows:
                row["values"] = {k:row["values"][k] for k in keys}
                row["sources"] = {k:row["sources"][k] for k in keys if k in row["sources"]}
            if fmt == "csv":
                buf = io.StringIO()
                writer = csv.writer(buf)
                writer.writerow(["end", "currency", *keys])
                for row in rows:
                    writer.writerow([row["end"], row["currency"], *row["values"].values()])
                return buf.getvalue()
            return dict(items=rows, fields=keys, ratios=RATIOS, total=len(rows))
        cond.append("ticker=?")
        args.append(company["ticker"])
    for k, sql in (("form", "form=?"), ("start", "filed>=?"), ("end", "filed<=?")):
        if k in p:
            cond.append(sql)
            args.append(p[k])
    return page("*", "FROM filing JOIN company USING(cik) WHERE "+" AND ".join(cond),
                "ingested DESC,filed DESC,id DESC", args)


class Limit:
    def __init__(self, rate):
        if rate < 1:
            raise ValueError("Invalid API_RPM")
        self.rate = rate
        self.hits = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, ip):
        now = time.monotonic()
        with self.lock:
            if len(self.hits) > 10000:
                self.hits = defaultdict(deque, {k:v for k, v in self.hits.items() if v and v[-1] > now-60})
                if len(self.hits) > 10000 and ip not in self.hits:
                    return False
            q = self.hits[ip]
            while q and q[0] <= now-60:
                q.popleft()
            if len(q) >= self.rate:
                return False
            q.append(now)
            return True


limiter = Limit(int(os.getenv("API_RPM", "180")))
admission = ReadAdmission(int(os.getenv("API_READ_SLOTS", "2")), int(os.getenv("API_READ_QUEUE", "250")))
ASSETS = {"/":("index.html", "text/html"), "/app.js":("app.js", "text/javascript"), "/style.css":("style.css", "text/css")}


def response(path, query="", ip="local"):
    mime = "application/json"
    try:
        if len(query) > 8192 or len(path) > 1024:
            raise ValueError("Query too long")
        if path in ASSETS:
            file, mime = ASSETS[path]
            return 200, mime, (ROOT/"static"/file).read_bytes()
        if not limiter.allow(ip):
            return 429, mime, b'{"error":"Rate limit reached"}'
        if path == "/openapi.json":
            obj = openapi()
        else:
            if not path.startswith(BASE+"/"):
                raise LookupError("Unknown path")
            pairs = parse_qsl(query, max_num_fields=25, keep_blank_values=True)
            if len(dict(pairs)) != len(pairs):
                raise ValueError("Duplicate parameter")
            with admission.slot(timeout=5) as granted:
                if not granted:
                    return 429, mime, b'{"error":"Read capacity reached; retry later"}'
                with closing(connect()) as db:
                    db.execute("PRAGMA query_only=ON")
                    db.execute("BEGIN")
                    obj = dispatch(db, path[len(BASE):], dict(pairs))
        if isinstance(obj, str):
            return 200, "text/csv", obj.encode()
        return 200, mime, json.dumps(obj, allow_nan=False).encode()
    except (LookupError, ValueError) as exc:
        return (404 if isinstance(exc, LookupError) else 400), mime, json.dumps({"error":str(exc)}).encode()
    except Exception as exc:
        print(json.dumps({"error":type(exc).__name__}), file=sys.stderr)
        return 500, mime, b'{"error":"Internal error"}'


HEADERS = {"X-Content-Type-Options":"nosniff", "Content-Security-Policy":
           "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"}


def application(env, start):
    from http import HTTPStatus
    if env["REQUEST_METHOD"] == "GET":
        code, mime, body = response(env["PATH_INFO"], env["QUERY_STRING"], env["REMOTE_ADDR"])
    else:
        code, mime, body = 405, "application/json", b'{"error":"GET required"}'
    start(f"{code} {HTTPStatus(code).phrase}", [("Content-Type", mime+"; charset=utf-8"), *HEADERS.items()])
    return [body]
