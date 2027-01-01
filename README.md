# EdgarDB

[Engineering guide and 100 interview questions](docs/engineering-guide/README.md)

[Research report](research/PAPER.md) · [Temporal history and MCP quickstart](docs/research-tools.md) · [Governance](GOVERNANCE.md)

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-234667)](pyproject.toml) [![License Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-175954)](LICENSE) [![SQLite FTS5](https://img.shields.io/badge/SQLite-FTS5-315575)](edgardb/001.sql)

Search SEC disclosures, trace a financial observation to its filing and compare what an issuer changed between reporting periods. A local-first research tool with a Python client, versioned HTTP API and TypeScript workspace.

**Version 1.0.0rc2 — release candidate, not stable.** Run locally with bundled, clearly labeled excerpts or ingest genuine SEC primary filings. No hosted service or PyPI release is implied.

![Research workspace with the offline dataset](docs/home.png)

- [Architecture](ARCHITECTURE.md) — storage, retrieval, financial provenance and concurrency.
- [Benchmarks](BENCHMARKS.md) — actual results, raw artifacts, commands and caveats.
- [Release readiness and reviewer checklist](docs/release-readiness.md) — outstanding gates and release procedure.

Observed RC2 evidence: **950 genuine SEC primary filings / 612,412 passages** across 19 issuers (20 issuer identities; one historical mapping gap); 6/6 selected original financial statement comparisons matched, with one legacy provenance anomaly retained in the audit. Synthetic 100-reader five-minute soak: 124,574 reads, zero observed errors. MiniLM fusion conditional FiQA nDCG@10 .463163 versus BM25 .334378. See the report for scope, caveats and all raw evidence.

Ranked BM25 remains the recommended general search mode. Optional MiniLM/FAISS is experimental, despite promising measured relevance on a restricted FiQA corpus.

## Start locally

Python 3.10+ with SQLite FTS5 is enough for the basic application. The compiled UI ships with the package. From the project root run

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
edgardb demo
edgardb serve
```

Open [localhost:8000](http://localhost:8000). On macOS, `Start.command` runs both commands. The demo is idempotent. Search for `"supply chain"`, open Apple, select a financial value to inspect its sources, then compare its two annual filings.

For FastAPI, the interactive Swagger interface at `/docs` and local semantic search, use Docker Compose.

```sh
cp .env.example .env
docker compose up --build -d
docker compose exec app edgardb demo
```

The database lives in a named volume. Use `edgardb audit-index` with ingestion paused to check SQLite, foreign keys and FTS postings against stored passage content without repair. `docker compose down` stops the app. Copy a SQLite database with the SQLite backup API if a writer is active.

## Load company disclosures

Install with `python3 -m pip install ".[server,semantic]"` in a virtual environment, or prepend `docker compose exec app` to the commands below. Set `SEC_USER_AGENT` to an organization name followed by a real contact email. Compose reads `.env` on startup. For a local shell export the variable directly. Keep private contacts out of Git.

```sh
edgardb ingest AAPL MSFT --form 10-K --start 2024-01-01 --end 2025-12-31
edgardb ingest BRK-B,NVDA --form 10-Q --form 10-Q/A --start 2025-01-01
edgardb status
edgardb audit-index
edgardb search '"supply chain"' --form 10-K
edgardb search 'artificial intelligence' --mode hybrid --ticker MSFT
edgardb financials MSFT --period annual --years 5 --as-of 2025-12-31
edgardb compare AAPL 2024 2025
```

An unbounded first import scans the issuer's supported history. Start with a narrow window. A later unfiltered import uses a seven-day overlap after a successful unbounded run. Use `--refresh` to re-fetch or explicit dates to backfill. A single process defaults to three requests per second with a ceiling of three. Run one writer and account for other traffic from the same network. Review the [SEC access guidance](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data) and [EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces).

## Compare disclosures

![Side by side sample comparison](docs/compare.png)

The reader groups text into sections, links to the primary document and supports literal find. Compare any two accessions from the same issuer and form family. Changes are aligned within sections. The sample compares excerpt selection, so check the originals before drawing conclusions about an omission.

## Python

```python
from edgardb import EdgarDB

db = EdgarDB()
apple = db.company("AAPL")
financials = apple.financials(period="annual", years=5)
results = db.search("artificial intelligence", form="10-K")
comparison = apple.compare(form="10-K", years=[2024, 2025])
print(financials[0]["sources"]["revenue"])
```

The SDK uses the running server. `apple.frame()` requires the `frames` extra. For two quarterly filings pass the full accession numbers to `db.compare(a, b)`. See [research.py](examples/research.py).

## REST API

```sh
curl 'http://localhost:8000/api/v1/health'
curl 'http://localhost:8000/api/v1/search?q=tariffs&ticker=AAPL&limit=10'
curl 'http://localhost:8000/api/v1/companies/AAPL/financials?format=csv'
curl 'http://localhost:8000/api/v1/compare?ticker=AAPL&first=2024&second=2025'
```

Demo health response

```json
{"companies":10,"filings":11,"samples":11,"passages":13,"observations":51,"status":"ok"}
```

[OpenAPI](docs/openapi.json) · [API guide](docs/api.md) · [Architecture](ARCHITECTURE.md) · [Decisions](docs/decisions.md)

## Engineering

SQLite WAL transactions store filings, passages and financial observations, with FTS5 triggers maintaining the lexical index. The API serves a coherent database snapshot per request. Optional dense retrieval uses persisted vectors, exact cosine and snapshot-bound HNSW; financial comparisons carry accession-level evidence. See the [architecture diagram](ARCHITECTURE.md), [database schema](docs/schema.md), [benchmark methodology](BENCHMARKS.md) and [CLI help](docs/walkthrough.md).

## Limits and verification

- Single-writer, single-host design. Keep it on a trusted network. The process-local request limiter provides no authentication.
- 10-K, 10-Q, 8-K, 20-F, 6-K, S-1, DEF 14A, 13F-HR and their /A forms are eligible for primary document retrieval. Exhibits, separate 13F holdings tables, embedded PDF OCR and custom XBRL extensions are outside scope.
- Text extraction and section boundaries are heuristic. An excerpt match may be a table of contents. Exact phrases cannot cross passage boundaries. Semantic and hybrid modes require NumPy (except hybrid at lexical weight 1). Large scopes use bounded candidate reranking; totals are candidate counts, not exhaustive corpus matches.
- Review [financial conventions](docs/engineering.md) before using results. Company Facts can change. A filing date cannot resolve intraday availability.
- Use the [release checklist](docs/release-readiness.md) for validation scope. See [the walkthrough](docs/walkthrough.md) for a short demo, notebook and deployment instructions.

See [CONTRIBUTING.md](CONTRIBUTING.md) for tests, builds and review expectations. Licensed under [Apache 2.0](LICENSE). The license applies to project code. Filing excerpts remain attributable to the linked issuers.
