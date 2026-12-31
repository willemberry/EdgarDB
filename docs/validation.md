# Release evidence

This branch is a prerelease. It keeps the local SQLite design and measures a bounded workload. It does not establish multi-tenant capacity.

## Reproduce the live workload

Use a fresh directory for the database. Export SEC_USER_AGENT privately with your organization and real contact email. Run one ingestion process at a time. This command makes real SEC requests.

```sh
export EDGAR_DB="$PWD/validation.db"
export SEC_RPS=2
python -m edgardb.cli ingest AAPL MSFT --start 2017-01-01 --end 2025-12-31 --form 10-K --form 10-Q --form 8-K --max-filings 100
python benchmarks/validate.py "$EDGAR_DB"
```

The cap counts previously unindexed primary document attempts, not HTTP requests. Metadata, retries and Company Facts are additional requests. Repeating this command continues the backfill. To reproduce a run from scratch use another empty database. SEC metadata can change. [Exact accessions](../benchmarks/apple100.txt) identify the observed cohort.

The initial run used an AMD EPYC 9V74 Linux x86-64 sandbox, Python 3.12.16 and SQLite 3.55.0. It stopped within AAPL, after 8 annual, 24 quarterly and 68 current reports. The CLI took 97.085 seconds including network, parsing, facts and indexing. Its 57,987 passages occupied a database of 15,945,728 bytes including indexes and facts. No demo filings were present. The validation process peaked at 26,220 KiB RSS on Linux. This excludes ingestion memory.

| BM25 query | Matches | p50 ms | p95 ms | p99 ms |
| --- | ---: | ---: | ---: | ---: |
| "supply chain" | 54 | 3.04 | 8.28 | 16.09 |
| interest rate | 433 | 4.03 | 10.55 | 15.77 |
| artificial intelligence | 12 | 0.73 | 2.42 | 3.67 |

[Raw measurements](../benchmarks/live100.json) include serial throughput and a query plan for the FTS join. Each query uses one warm connection, five warmups, 100 serial samples, an exact count and up to 20 passages. Network and rendering are excluded. FTS chooses candidate rowids and SQLite uses primary key and CIK indexes for metadata. No embedding service was added. The eight-query [offline comparison](../benchmarks/linux.json) is too small to justify a production model choice.

## Financial checks

The validator requires the November 1, 2024 publication cutoff, USD, the [Apple FY2024 filing](https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm), its Company Facts accession and matching consolidated line labels and amounts in the primary text. It checks revenue, net income, assets, operating cash flow and capital expenditure. The last is a positive spend magnitude. Five matching numbers do not validate every issuer. Debt remains null when a mapped current component is missing. The sample contains a transcribed total. Never fill this gap with the noncurrent balance alone.

The 6-K family is searchable. A 6-K can supply a comparative observation but is not automatically a quarter. Reporting periods still need an indexed 10-Q, 10-K or 20-F family anchor. The IFRS regression uses constructed EUR facts. Live foreign-issuer and restatement reconciliation remain release gates.

## Design and acceptance gates

```mermaid
erDiagram
  COMPANY }o--o{ FILING : "CIK lookup"
  FILING ||--o{ PASSAGE : contains
  PASSAGE ||--|| CORPUS : "FTS rowid"
  COMPANY }o--o{ FACT : "CIK lookup"
  COMPANY }o--o| CHECKPOINT : "shared by CIK"
```

A ticker is not a stable issuer key. Facts may reference an accession whose document was never downloaded. The joins on CIK above are logical, not foreign keys.

- Validate each successive stage on a dedicated live database. Count distinct primary filings and run `edgardb audit-index`, financial and search checks. Continue to 1,000 and then 10,000 live filings only after inspecting errors and disk usage. The synthetic million-passage benchmark in advanced.md does not satisfy these live gates. Select enough tickers and use the remaining count as the cap.
- Require no unexplained statement mismatches across reviewed US and foreign issuers. Check original and amended filings at separate cutoffs.
- Require clean Python matrix, UI, browser, Docker and dependency jobs. Verify a clean wheel install and an isolated hosted load test before stable release.
- Keep public hosting, package publication and announcements on hold until the owner approves them.
