"""Python client for the EdgarDB v1 API."""
from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from urllib.parse import urlencode
from urllib.request import urlopen
from urllib.error import HTTPError


class APIError(ValueError):
    """HTTP failure with a machine-readable status and server message."""
    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(message)


class EdgarDB:
    def __init__(self, base_url: str="http://localhost:8000", timeout: float=30):
        self.url = base_url.rstrip("/")+"/api/v1"
        self.timeout = timeout

    def get(self, path: str, **params) -> dict:
        try:
            with urlopen(self.url+path+"?"+urlencode(params), timeout=self.timeout) as res:
                return json.load(res)
        except HTTPError as exc:
            try:
                payload = json.loads(exc.read(8192))
                message = payload["error"]
            except (ValueError, KeyError, TypeError):
                message = f"HTTP {exc.code}"
            raise APIError(exc.code, str(message)) from exc

    def passages(self, q: str, **filters) -> Iterator[dict]:
        """Iterate over a stable local index without loading every page."""
        offset = int(filters.pop("offset", 0))
        while True:
            page = self.search(q, offset=offset, **filters)
            yield from page["items"]
            offset += len(page["items"])
            if not page["items"] or offset >= page["total"]:
                return

    def filing(self, accession: str) -> dict:
        return self.get("/filings/"+accession)

    def sections(self, accession: str) -> dict:
        return self.get("/filings/"+accession+"/sections")

    def company(self, ticker: str) -> Company:
        return Company(self, ticker.upper().replace(".", "-"))

    def search(self, q: str, **filters) -> dict:
        return self.get("/search", q=q, **filters)

    def compare(self, a: str, b: str) -> dict:
        return self.get("/compare", a=a, b=b)


@dataclass(frozen=True)
class Company:
    db: EdgarDB
    ticker: str

    def fetch(self, resource="", **params) -> dict:
        return self.db.get("/companies/"+self.ticker+resource, **params)

    def filings(self, **filters) -> dict:
        return self.fetch("/filings", **filters)

    def financials(self, period="annual", years=5, **options) -> list[dict]:
        if options.get("format", "json") != "json":
            raise ValueError("Use the HTTP endpoint for CSV exports")
        return self.fetch("/financials", period=period, years=years, **options)["items"]

    def revisions(self, metric, end, as_of, unit="USD") -> list[dict]:
        return self.fetch("/revisions", metric=metric, end=end, as_of=as_of, unit=unit)["items"]

    def frame(self, **options):
        import pandas as pd
        return pd.DataFrame({r["end"]:r["values"] for r in self.financials(**options)}).T

    def compare(self, form: str, years: list[int]) -> dict:
        if len(years) != 2 or form == "10-Q":
            raise ValueError("Use two annual report years or db.compare with explicit accession numbers")
        return self.db.get("/compare", ticker=self.ticker, form=form, first=years[0], second=years[1])
