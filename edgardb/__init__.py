"""Python client for the EdgarDB v1 API."""
from __future__ import annotations

import json
from dataclasses import dataclass
from urllib.parse import urlencode
from urllib.request import urlopen
from urllib.error import HTTPError


class EdgarDB:
    def __init__(self, base_url: str="http://localhost:8000", timeout: float=30):
        self.url = base_url.rstrip("/")+"/api/v1"
        self.timeout = timeout

    def get(self, path: str, **params) -> dict:
        try:
            with urlopen(self.url+path+"?"+urlencode(params), timeout=self.timeout) as res:
                return json.load(res)
        except HTTPError as exc:
            raise ValueError(exc.read().decode()) from exc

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

    def financials(self, period="annual", years=5, **options) -> list[dict]:
        return self.fetch("/financials", period=period, years=years, **options)["items"]

    def frame(self, **options):
        import pandas as pd
        return pd.DataFrame({r["end"]:r["values"] for r in self.financials(**options)}).T

    def compare(self, form: str, years: list[int]) -> dict:
        if len(years) != 2 or form == "10-Q":
            raise ValueError("Use two annual report years or db.compare with explicit accession numbers")
        return self.db.get("/compare", ticker=self.ticker, form=form, first=years[0], second=years[1])
