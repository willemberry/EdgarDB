# API reference

All data endpoints are GET requests under `/api/v1`. Use the developer tab to run a query, or open `/docs` with the FastAPI adapter. The packaged [OpenAPI schema](openapi.json) describes accepted parameters.

| Resource | Selectors | Response |
|---|---|---|
| /health | none | status and local counts |
| /companies | q, limit, offset | issuer page |
| /companies/{ticker} | ticker | issuer identity, CIK and available industry |
| /filings or /companies/{ticker}/filings | form, start, end, limit, offset | accession metadata page |
| /companies/{ticker}/financials | period, years, as_of, currency, format | statements with ratios and evidence |
| /companies/{ticker}/metrics | same as financials | derived metrics only |
| /filings/{id} | dashed accession | filing metadata |
| /filings/{id}/sections | dashed accession | section names with passage IDs and text |
| /search | q, ticker, company, form, start, end, section, mode, weight, pool, limit, offset | ranked passages with scores, excerpts and character spans |
| /compare | a and b, or ticker and first and second report years, optional form and currency | before, after, changes, financials |

Pages contain `items`, `total`, `limit` and `offset`. The default limit is 20, maximum 100. Use ISO dates with inclusive boundaries. A statement window is 1–100 years of annual or quarterly data, newest first, up to four rows per year for quarterly data. The default currency is USD. CSV omits provenance, so retain a JSON export for audit work.

Use `mode=lexical` with double quotes for exact token phrases. `semantic` and `hybrid` use local NumPy. `weight` between 0 and 1 sets the lexical contribution for hybrid ranking. The issuer filter matches a substring of the company name, while ticker is exact. Highlights are zero-based, end-exclusive character ranges within the excerpt. Semantic and hybrid responses include a `retrieval` metadata object with `scope` (`full_scope` or `fts_candidates`), `candidate_limit`, `candidates`, `lexical_candidates` and `approximate`. When approximate, the total refers only to admitted ranked candidates, not a corpus-wide match count. The lexical mode remains exhaustive. Ranked mode uses exact disjunctive BM25 counts. Vector mode searches persisted feature-hash vectors; its retrieval metadata includes model, dimension, indexed and eligible counts. It reports partial coverage explicitly and requires `limit + offset <= 10000`. Build missing vectors using `edgardb vector-sync`. Fusion mode independently ranks disjunctive BM25 and persisted feature-hash vectors, combines them by weighted RRF, and reports per-channel rank provenance, overlap and vector coverage. Pool defaults to 50 (1–512), lexical weight defaults to .97; its total describes the bounded candidate union. Use ranked BM25 for recommended general ranked search; held-out FiQA fusion did not improve nDCG@10. See [RC measurements](release-candidate.md) and [advanced infrastructure](advanced.md).

Errors return an error string with HTTP 400 for invalid requests, 404 for missing records, 429 for the per-IP rolling minute limit or read admission saturation, or 500 for an unexpected server error. API_RPM defaults to 180. Static assets are exempt. The development server is for loopback use.

Example query after loading the demo

```sh
curl 'http://localhost:8000/api/v1/filings/0000320193-25-000079/sections'
```

## SDK pagination

Use `db.passages("supply chain", limit=10)` to iterate a stable index. Each page has its own read snapshot. Concurrent indexing can shift offsets between requests. Use `db.filing(accession)`, `db.sections(accession)` or `db.company("AAPL").filings(form="10-K")` for evidence. HTTP failures raise `edgardb.APIError` with a numeric status. Duplicate query keys and mixed comparison selectors return HTTP 400.

Dynamic reads use a process-local FIFO gate: API_READ_SLOTS (default 2), API_READ_QUEUE (default 250) and a five-second admission deadline. Excess work receives HTTP 429. Section and comparison requests enforce bounded passage and character budgets; use narrower filing selections where possible. The snapshot-bound neural backend is experimental and is not a new HTTP retrieval mode.

## Revision history

GET /api/v1/companies/AAPL/revisions?metric=revenue&end=2025-09-27&as_of=2025-12-31&unit=USD

Use `db.company("AAPL").revisions("revenue","2025-09-27","2025-12-31")` for the equivalent SDK query. The issuer uses today's local ticker mapping. Each observation includes its accession, concept, dates, unit, first local archival time and value. The cutoff constrains filing dates only. A changed value is a review flag. Ordering within one day or a single accession does not prove chronology. Missing history tables return 404. No matching period yields an empty list.

For strict dual-time evidence, edgardb.evidence.known(db, accession, public_by, observed_by) requires explicit UTC offsets and supported publication evidence. Use a database with the source_version table initialized by source ingestion. Public timestamps are absent by default. SEC acceptance alone never establishes dissemination. The SDK financial statements still use date-level cutoffs. For actual local state use verified snapshots.

EDGAR_SOURCE_CACHE optionally names an operator-owned local directory outside the checkout. It stores UTF-8 decoded source text by digest, deduplicates identical bodies and refuses collisions with corrupt files. It does not skip HTTP validation on a forced refresh. Orphaned cache entries can survive a database rollback. Budget disk and restrict directory permissions.
