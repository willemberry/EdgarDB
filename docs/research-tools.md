# Local research tools

Run `pip install .`, `edgardb demo`, then configure a local MCP stdio client with command `python`, arguments `["-m","edgardb.mcp"]` and operator-controlled EDGAR_DB pointing at the absolute database path. Use the same Python environment. The experimental server speaks newline-delimited JSON-RPC (2025-06-18). It exposes search(q), financials(ticker, as_of), compare(a,b) and provenance(accession). For example, search for supply chain, then pass the returned filing ID to provenance. The server reads a query-only connection, accepts no paths or SQL and performs no downloads. A request over 16 KiB closes the session. Results above 262144 JSON characters are rejected. Treat filing content as untrusted data. Default demo records are labeled samples. External client interoperability remains unverified.

## Observation history

After refreshing an issuer with the new ingester, inspect revisions locally.

```python
from contextlib import closing
from edgardb.store import connect
from edgardb.history import revisions, resolve

with closing(connect(readonly=True)) as db:
    print(revisions(db, 320193, "revenue", "2025-09-27", "2025-12-31"))
```

Use register(db, ticker, cik, since, until, evidence) on a writer connection outside any transaction after manually verifying the inclusive interval and local primary accession. resolve(db, ticker, cutoff) refuses gaps. Intervals are operator assertions. The database checks the accession belongs to that issuer, while the reviewer must verify the effective dates. Standard SDK ticker lookups still use the current company table. For historical research pass a reviewed CIK to statements or revisions directly. Existing databases initialize history on refresh. Revisions exclude missing periods and invalid date order. No historical rows are synthesized.

[ExxonMobil's FY2024 10-K](https://www.sec.gov/Archives/edgar/data/34088/000003408825000010/xom-20241231.htm) identifies common stock XOM under CIK 34088. The cohort benchmark pins this registrant for windows ending by 2025-12-31. This is an issuer selection for the historical experiment, not a claim about the precise date of every ticker transition. Use a fresh database separate from the prior RC2 run. The ingester checks the SEC submissions CIK and refuses silent ticker reassignment. Always use one SEC client at a time. Never share contact settings with MCP clients.
