"""Single-writer, resumable SEC client. All network requests share one clock."""
import asyncio
import json
import os
import re
import sys
import time
from datetime import date, timedelta
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .finance import normalize
from .store import ALLOWED, ROOT, parse, save

DATA = "https://data.sec.gov/"
SEC = "https://www.sec.gov/"


class Client:
    def __init__(self):
        self.agent = os.getenv("SEC_USER_AGENT", "").strip()
        if not re.fullmatch(r".+\s+[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}", self.agent) or "example." in self.agent:
            raise ValueError("Set SEC_USER_AGENT to your organization and real contact email")
        rate = float(os.getenv("SEC_RPS", "3"))
        if not 0 < rate <= 8:
            raise ValueError("SEC_RPS must be positive and at most 8")
        self.interval = 1/rate
        self.next = 0.0
        self.lock = asyncio.Lock()
        self.directory = None
        self.requests = 0
        self.retries = 0
        self.request_seconds = 0.0

    def read(self, url):
        with urlopen(Request(url, headers={"User-Agent":self.agent}), timeout=45) as response:
            data = response.read(100_000_001)
            if len(data) > 100_000_000:
                raise ValueError("Response exceeds 100 MB")
            return data.decode("utf-8", errors="replace")

    async def get(self, url):
        for attempt in range(5):
            async with self.lock:
                await asyncio.sleep(max(0, self.next-time.monotonic()))
                self.next = time.monotonic()+self.interval
            started = time.perf_counter()
            self.requests += 1
            try:
                return await asyncio.to_thread(self.read, url)
            except OSError as exc:
                if attempt == 4 or isinstance(exc, HTTPError) and exc.code not in (429, 500, 502, 503, 504):
                    raise
                self.retries += 1
                delay = exc.headers.get("Retry-After", "") if isinstance(exc, HTTPError) else ""
                wait = max(2**attempt, int(delay) if delay.isdigit() else 0)
                async with self.lock:
                    self.next = max(self.next, time.monotonic()+wait)
                await asyncio.sleep(wait)
            finally:
                self.request_seconds += time.perf_counter()-started
        raise RuntimeError("No response")

    async def json(self, url):
        # Only ticker metadata is shared between runs on a long-lived client.
        if url != SEC+"files/company_tickers.json":
            return json.loads(await self.get(url))
        if self.directory is None or time.monotonic() >= self.directory[0]:
            self.directory = (time.monotonic()+900, json.loads(await self.get(url)))
        return self.directory[1]


async def ingest(db, symbols, start=None, end=None, forms=ALLOWED, client=None, refresh=False, max_filings=None, observer=None):
    if max_filings is not None and max_filings < 1:
        raise ValueError("max_filings must be positive")
    attempted = 0
    def emit(event, **fields):
        if observer is not None:
            observer(dict(event=event, **fields))
    client = client or Client()
    directory = await client.json(SEC+"files/company_tickers.json")
    lookup = {x["ticker"].upper():int(x["cik_str"]) for x in directory.values()}
    if not set(forms) <= ALLOWED:
        raise ValueError("Unsupported form")
    failures = []
    for symbol in symbols:
        ticker = symbol.upper().replace(".", "-")
        cik = lookup.get(ticker)
        if not cik:
            raise ValueError("Unknown SEC ticker "+ticker)
        key = f"CIK{cik:010d}.json"
        sub = await client.json(DATA+"submissions/"+key)
        with db:
            db.execute("INSERT OR REPLACE INTO company VALUES(?,?,?,?,?)",
                       (ticker, cik, sub["name"], sub.get("sic"), sub.get("sicDescription")))
        try:
            facts = await client.json(DATA+"api/xbrl/companyfacts/"+key)
        except HTTPError as exc:
            if exc.code != 404:
                raise
        else:
            with db:
                if not isinstance(facts.get("facts"), dict) or int(facts.get("cik", cik)) != cik:
                    raise ValueError("Invalid Company Facts payload for "+ticker)
                started = time.perf_counter()
                observations = list(normalize(cik, facts))
                extraction = time.perf_counter()-started
                started = time.perf_counter()
                db.execute("DELETE FROM fact WHERE cik=? AND source='companyfacts'", (cik,))
                db.executemany("INSERT OR REPLACE INTO fact VALUES(?,?,?,?,?,?,?,?,?,?,?)", observations)
            emit("facts", ticker=ticker, observations=len(observations), extraction_seconds=extraction,
                 persistence_seconds=time.perf_counter()-started)
        last = db.execute("SELECT last_filed FROM checkpoint WHERE cik=?", (cik,)).fetchone()
        since = start or ((date.fromisoformat(last[0])-timedelta(days=7)).isoformat() if last and last[0] and not refresh and not end and set(forms) == ALLOWED else "0001-01-01")
        until = end or date.today().isoformat()
        batches = [sub["filings"]["recent"]]
        for page in sub["filings"].get("files", []):
            if page["filingTo"] >= since and page["filingFrom"] <= until:
                batches.append(DATA+"submissions/"+page["name"])
        high = None
        pending = []
        previous_failures = len(failures)

        async def fetch_one(a, form, filed, report, url):
            try:
                started = time.perf_counter()
                content = await client.get(url)
                retrieval = time.perf_counter()-started
                if content.lstrip().startswith("%PDF") or "Request Rate Threshold Exceeded" in content[:2000]:
                    raise ValueError("No usable primary document")
                started = time.perf_counter()
                parts = parse(content, form)
                parsing = time.perf_counter()-started
                started = time.perf_counter()
                changed = save(db, cik, a, form, filed, report, url, parts)
                emit("filing", ticker=ticker, accession=a, form=form, filed=filed,
                     passages=len(parts), changed=changed, retrieval_seconds=retrieval, parsing_seconds=parsing,
                     persistence_seconds=time.perf_counter()-started)
                print(json.dumps(dict(ticker=ticker, id=a, passages=len(parts))), file=sys.stderr)
            except (OSError, ValueError) as exc:
                failures.append(a)
                emit("failure", ticker=ticker, accession=a, error=type(exc).__name__)
                print(json.dumps(dict(id=a, error=str(exc))), file=sys.stderr)

        async def flush():
            await asyncio.gather(*(fetch_one(*args) for args in pending))
            pending.clear()

        for batch in batches:
            if max_filings is not None and attempted >= max_filings:
                break
            if isinstance(batch, str):
                batch = await client.json(batch)
            for i, form in enumerate(batch["form"]):
                if form not in forms:
                    continue
                try:
                    filed = date.fromisoformat(batch["filingDate"][i]).isoformat()
                    a = batch["accessionNumber"][i]
                    if not isinstance(a, str) or not re.fullmatch(r"[0-9-]+", a):
                        raise ValueError("Invalid accession")
                except (KeyError, IndexError, TypeError, ValueError):
                    failures.append(f"{ticker} malformed submission row {i}")
                    continue
                if not since <= filed <= until:
                    continue
                high = max(high or filed, filed)
                if not refresh and db.execute("SELECT 1 FROM filing WHERE id=? AND sample=0", (a,)).fetchone():
                    continue
                if max_filings is not None and attempted >= max_filings:
                    break
                attempted += 1
                file = (batch.get("primaryDocument") or [])[i:i+1]
                file = file[0] if file else ""
                if not file or not re.fullmatch(r"[\w./-]+", file) or ".." in file or file.startswith("/"):
                    failures.append(a)
                    continue
                url = SEC+f"Archives/edgar/data/{cik}/{a.replace('-', '')}/{file}"
                reports = batch.get("reportDate") or []
                pending.append((a, form, filed, reports[i] if i < len(reports) else "", url))
                if len(pending) == 4:
                    await flush()
        await flush()
        if max_filings is not None and attempted >= max_filings:
            break
        if max_filings is None and len(failures) == previous_failures and not start and not end and set(forms) == ALLOWED and high:
            with db:
                db.execute("INSERT OR REPLACE INTO checkpoint VALUES(?,CURRENT_TIMESTAMP,?)", (cik, high))
    if failures:
        raise RuntimeError("Rerun failed accessions: "+", ".join(failures))


def demo(db):
    for row in json.loads((ROOT/"sample.json").read_text()):
        cik, a = row["cik"], row["id"]
        with db:
            db.execute("INSERT OR IGNORE INTO company(ticker,cik,name) VALUES(?,?,?)", (row["ticker"], cik, row["name"]))
            if db.execute("SELECT 1 FROM filing WHERE id=? AND sample=0", (a,)).fetchone():
                continue
            for metric, value in row["values"].items():
                stock = metric in {"assets", "cash", "liabilities", "equity", "debt"}
                unit = "USD/shares" if metric == "eps" else "USD"
                db.execute("INSERT OR IGNORE INTO fact VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                           (cik, metric, "10-K:"+metric, unit, "" if stock else row["start"], row["report"], row["filed"],
                            a, str(value if metric == "eps" else value*1000000), "sample", 99))
        save(db, cik, a, "10-K", row["filed"], row["report"], row["url"], [tuple(x) for x in row["passages"]], True)
