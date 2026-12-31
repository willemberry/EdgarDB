# EdgarDB

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-234667)](pyproject.toml) [![License Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-175954)](LICENSE) [![SQLite FTS5](https://img.shields.io/badge/SQLite-FTS5-315575)](edgardb/001.sql)

Search SEC disclosures, trace a financial observation to its filing and compare what an issuer changed between reporting periods. A local-first research tool with a Python client, versioned HTTP API and TypeScript workspace.

**Version 1.0.0rc1 · release candidate (not stable).** The offline dataset contains short excerpts and 51 transcribed observations from 11 annual reports across 10 issuers. A separate live run indexed 100 Apple filings. [Release candidate evidence and gates](docs/release-candidate.md) · [Earlier validation](docs/validation.md). No public service is operated by this project.

![Research workspace with the offline dataset](docs/home.png)

## Verified engineering evidence

| Workload | Result |
|---|---|
| Real SEC ingestion (earlier Apple-only run) | 100 filings, 57,987 passages |
| Synthetic ingestion (earlier offline run) | 1,000,000 passages; 19.654 s |
| Independent FiQA evaluation (current RC, 448 untouched test topics) | Ranked BM25 nDCG@10 **0.236403**; independent RRF 0.232886 |
| Synthetic concurrent mixed workload (current RC) | 1–100 readers, 5 × 8 s stages, 0 observed errors |
| Local verification | 51 Python tests; 90% line coverage (including optional neural tests) |

Ranked disjunctive BM25 remains the recommended general ranked search method.
Strict lexical mode retains phrase/AND semantics. The optional snapshot-bound MiniLM/FAISS backend is experimental: the full real-model ANN benchmark did not complete, and it is not the default retriever. See [technical design and limitations](docs/release-candidate.md) and [reviewer guide](docs/reviewer-guide.md).

## Start locally

Python 3.10+ with SQLite FTS5 is enough for the basic application. The compiled UI ships with the package. From the project root run

```sh
python3 -m edgardb.cli demo
python3 -m edgardb.cli serve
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

An unbounded first import scans the issuer's supported history. Start with a narrow window. A later unfiltered import uses a seven-day overlap after a successful unbounded run. Use `--refresh` to re-fetch or explicit dates to backfill. A single process defaults to three requests per second with a ceiling of eight. Run one writer and account for other traffic from the same network. Review the [SEC access guidance](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data) and [EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces).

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

[OpenAPI](docs/openapi.json) · [API guide](docs/api.md) · [Architecture and methodology](docs/engineering.md) · [Decisions](docs/decisions.md)

## How it works

```mermaid
flowchart TD
  A[SEC submissions] --> B[Accession discovery]
  B --> C[Primary document parser]
  D[Company Facts] --> E[Observation mapping]
  C --> F[(SQLite and FTS5)]
  E --> F
  F --> G[Search, financials and comparison]
  G --> H[HTTP API]
  G --> I[CLI]
  H --> J[TypeScript UI]
  H --> K[Python SDK]
```

FTS5 scores passages with BM25. Optional local latent semantic analysis uses a truncated singular value decomposition. Hybrid retrieval combines ranks. The UI exposes filing date, section, issuer and form filters, source links, comparative tables and CSV downloads. Financial data uses explicit units, filing-date cutoffs and separate annual and quarterly contexts. A missing operand leaves a blank value.

## Live SEC validation

**100 filings · 57,987 passages · 5 financial line items reconciled.** The test used a single issuer. Three lexical queries returned the first 20 results and exact counts in 2.42–10.55 ms at p95 on the warm local index. [Reproduce the run](docs/validation.md).

## Scalable local retrieval

Large semantic and hybrid queries no longer reject the whole corpus. A two-stage retrieval pipeline admits up to 256 filtered FTS5 candidates, prioritizes conjunctive hits, expands to disjunctive matches, projects a bounded TF-IDF matrix with seeded randomized SVD, and fuses ranks. Small scopes are exhaustive over their filtered passages. Lexical search retains exact counts. Query reads are snapshot-consistent within a request. [Design, limits and benchmark](docs/retrieval.md).

## Persistent research infrastructure

- Versioned persistent feature-hash vector index with incremental synchronization and exact batched cosine top-k over indexed passages.
- Captured database vintages with SQLite online backup, SHA-256 verification and read-only historical queries.
- Bounded FTS5 segment merge, incremental vacuum where supported, and passive WAL checkpointing.
- Disjunctive BM25 for natural-language questions alongside strict lexical search.
- Reproducible **1,000,000-passage synthetic ingestion and concurrent read/write stress benchmark**; independent FiQA relevance judgments.

[Architecture, benchmarks, methodology and operations](docs/advanced.md).

On the separate 100-query FiQA confirmation sample, ranked BM25 achieved nDCG@10 0.2421, versus 0.1063 hybrid and 0.0301 persistent hash vectors. The million-passage local synthetic workload indexed in 19.654 seconds and passed a concurrent read/write stress test. See the methodology and limitations before interpreting these results.

## Synthetic measurements

On one Apple M2 with 16 GB memory, 400 synthetic documents produced 19,600 indexed passages. Parsing ran at 3,009 documents/s and indexing pre-parsed documents at 863 documents/s. FTS tables occupied 2,056,192 bytes. Network, SEC latency and concurrent users are excluded.

| Operation, ms | p50 | p95 | p99 |
|---|---:|---:|---:|
| Document lookup | 0.034 | 0.036 | 0.037 |
| Lexical search | 3.600 | 5.272 | 6.055 |
| Search handler including JSON | 3.991 | 4.799 | 5.604 |

A separate eight-query evaluation on the 13 selected passages yielded nDCG@5 of 0.859 lexical, 0.875 semantic and 0.984 hybrid. This is a smoke test with hand-authored judgments. [Method and reproduction](benchmarks/README.md) · [Raw measurements](benchmarks/results.json)

## Limits and verification

- Single-writer, single-host design. Keep it on a trusted network. The process-local request limiter provides no authentication.
- 10-K, 10-Q, 8-K, 20-F, 6-K, S-1, DEF 14A, 13F-HR and their /A forms are eligible for primary document retrieval. Exhibits, separate 13F holdings tables, embedded PDF OCR and custom XBRL extensions are outside scope.
- Text extraction and section boundaries are heuristic. An excerpt match may be a table of contents. Exact phrases cannot cross passage boundaries. Semantic and hybrid modes require NumPy (except hybrid at lexical weight 1). Large scopes use bounded candidate reranking; totals are candidate counts, not exhaustive corpus matches.
- Review [financial conventions](docs/engineering.md) before using results. Company Facts can change. A filing date cannot resolve intraday availability.
- Use the [release checklist](docs/validation.md) for validation scope. See [the walkthrough](docs/walkthrough.md) for a short demo, notebook and deployment instructions.

See [CONTRIBUTING.md](CONTRIBUTING.md) for tests, builds and review expectations. Licensed under [Apache 2.0](LICENSE). The license applies to project code. Filing excerpts remain attributable to the linked issuers.
