# What did the company say, and when did we know it?

A disclosure database has two clocks. The end of a fiscal year tells us what a reported value describes. The filing date tells us when an investor could have seen it. Apple's 2025 annual report, for example, describes the year ending September 27 and was filed October 31. Its comparative columns describe earlier years. A table keyed only by ticker and year cannot preserve the difference between a contemporary observation and a later revision.

EdgarDB starts with the accession number. It connects the primary document, the period covered by the report, and facts supplied to the SEC. A ticker is a lookup key that can change or refer to a different share class. The CIK identifies the reporting entity. Two indexed share classes can therefore expose the same accession under different tickers in an unfiltered result. Counts in health refer to stored records.

## Ingestion and recovery

The client resolves tickers from the SEC company ticker file, then reads the submissions JSON and its history file descriptors. Date windows determine which history pages to request. Form selection is exact, so an explicit 10-K filter excludes 10-K/A. The client requests the primary document identified in each submission record. For a 13F, the separately filed information table can contain most of the interesting data. Indexing the cover document does not reconstruct the portfolio.

All requests from one client pass through a monotonic clock under an asynchronous lock. The default is three requests per second. A blocking standard library read runs on a worker thread. Up to four primary downloads overlap. SQLite writes run serially on the event loop. A client caches the ticker directory for 15 minutes and reuses committed accessions. Capped runs never advance the full-history checkpoint. Transient errors and throttling trigger up to four retries with exponential delays. Integer Retry-After values provide a minimum delay. A forbidden response stops that request. Errors go to stderr without printing contact details.

The unit of recovery is an accession. HTML processing finishes before a write transaction begins. The database stores a digest of normalized passages. A refresh with identical passages skips the rewrite. Replacing a changed document deletes its old passages, cascades through the search index triggers and inserts the new passages in one transaction. Readers see the old or the new committed document. Different accessions remain distinct even if text matches. Amendments need their own audit trail.

A successful unfiltered synchronization advances an issuer checkpoint. A partial failure leaves that checkpoint behind. A retry visits the same window and skips already stored accessions. Explicit backfills and form-only imports do not advance the full-history checkpoint. A seven-day overlap catches short publication delays. Changes outside that overlap require a refresh. Company Facts refreshes in a separate transaction. A failed document import can therefore leave newer facts in the ledger than the available local document text.

## Financial observations

The raw key includes issuer, concept, metric, unit, start, end and accession. Values remain text until converted to decimal operands for calculations. The JSON table uses floating-point numbers for display. Original decimal strings appear under sources. Direct links target accession indexes so evidence can be checked even when the primary document has not been downloaded.

The concept list in `finance.py` is ordered. For example, the revenue candidates include contract revenue excluding assessed tax, generic revenues, sales revenue and IFRS revenue. The engine filters to standard US GAAP and IFRS company facts. It does not infer a bank's revenue by summing arbitrarily selected income categories. Entity-defined extensions and dimensions require additional work.

1. Select ingested 10-K, 20-F and 10-Q report ends available by the requested inclusive filing date. Amendments can contribute the same report end.
2. Filter observations by filing date and exact currency. EPS requires currency per share. There is no foreign exchange conversion.
3. For each metric and interval, prefer the most recently filed observation, then the configured concept order and accession as tie breakers. A later comparative column may revise a prior period. An amended filing omitting an observation leaves the last reported value available.
4. An instant fact has no start. Annual flows span 330–380 inclusive days and standalone quarters span 75–105 days. These windows accommodate many 52/53-week calendars. Transition years and stub periods can fall outside the windows.
5. For a missing quarterly flow, subtract the immediately preceding cumulative observation with the same start if the ends are one quarter apart. This also derives a fourth quarter from annual and nine-month totals. Never subtract cumulative EPS because weighted share denominators can differ. No quarter is inferred across a missing intermediate report end.

These rules describe a filing-date approximation. Later SEC corrections to historical entries can alter a refreshed dataset. An intraday backtest needs acceptance timestamps and versioned snapshots of the original submissions and facts. A date cutoff alone cannot reproduce the exact data feed seen at market open.

| Output | Definition |
|---|---|
| Revenue, gross profit, operating income, net income, diluted EPS | Direct mapped duration facts |
| Cash, assets, liabilities, equity | Direct mapped instant facts |
| Debt | Direct aggregate borrowings, otherwise mapped current debt plus noncurrent debt if both exist |
| Operating cash flow, capex | Operating cash generated and reported purchase outflows for property, plant and equipment |
| Free cash flow | Operating cash flow less capex |
| Revenue growth | Revenue divided by the comparable prior-year revenue, less one |
| Gross, operating, net and FCF margins | Corresponding profit or cash flow divided by revenue |
| ROE | Period net income divided by the average of beginning and ending equity. Quarterly returns are unannualized |
| Debt to equity | Debt divided by period-end equity |

Unknown operands and zero denominators return null. Negative denominators are retained. Margins and growth are fractional values in the API. The UI multiplies by 100, and comparisons display changes in percentage points. The demo uses selected financial statement lines in millions of dollars converted to base USD. Apple's demo debt sums commercial paper, current term debt and noncurrent term debt. The live mapper may have fewer usable debt concepts. A missing result is preferable to assuming one component was zero.

## Passage retrieval

The parser removes scripts, hidden inline XBRL headers, styles and repeated page labels. Block elements create passage boundaries. Tables are flattened by row. The index holds text and section tokens. A user query compiles into quoted FTS tokens joined by AND. Embedded quoted phrases retain token order. User strings are parameters, never SQL or HTML. BM25 weights section terms twice as heavily as body terms. The displayed score reverses the sign of SQLite's BM25 distance so larger values sort first.

An entire annual filing can mention a query term dozens of times in unrelated places. Returning a passage makes the match easier to inspect and gives a useful target for navigation. It also means that two words on opposite sides of a paragraph break will not match. The result count measures passages, and an issuer with many relevant paragraphs can dominate early ranks.

The optional semantic path builds a filtered passage-by-term matrix with at most 256 rows and 1,024 terms. Small filtered scopes are considered exhaustively; larger scopes admit FTS5 conjunctive matches first, then disjunctive matches, up to the candidate limit. Term frequency is logarithmic and inverse document frequency uses add-one smoothing. Exact SVD handles small matrices. Larger matrices use a seeded randomized range finder, oversampling by 16 and applying one power iteration before the reduced SVD. At most 64 axes project passages and query. Cosine similarity above 0.05 admits a result. The model learns only from its admitted subset; a synonym-only passage outside the lexical pool can be missed.

Hybrid mode uses weighted reciprocal rank fusion, each list contributing its weight divided by 60 plus its one-based rank. The default weights are 0.6 lexical and 0.4 semantic. Ties use passage ID and ticker. Exact phrases use lexical mode only. All database reads for one query share a savepoint snapshot; numerical work begins after the snapshot is released outside caller-owned transactions. Separate pages may still shift after a write. See [retrieval design](retrieval.md) for complexity, limitations and the reproducible scale benchmark.

## Persistent infrastructure

Schema v2 supports persisted feature-hash vectors, captured SQLite database vintages,
read-only snapshot queries and bounded maintenance. These are intentionally local
and do not imply a neural embedding service, ANN index, or retrospective historical data.
See [advanced architecture and evaluation](advanced.md).

## Comparing disclosures

A raw line diff tends to make formatting changes look like substantive edits. The parser recognizes Item 1A, Item 7 and the first part of quarterly Item 2, plus generic item labels. Unicode normalization, whitespace collapse and case folding remove common layout noise. Paragraph alignment uses matching subsequences within each section. Insertions and deletions remain visible. A replacement block is paired in order, followed by word-level alignment for highlighting.

This approach cannot determine whether an issuer quietly moved a disclosure to another part of the filing. Reordered paragraphs may look like insertions and deletions. All changes link to the original disclosures, and each side uses a financial snapshot at that filing's own date. A comparison of two amended versions on the same date lacks intraday ordering.

## Scaling boundaries

SQLite in write-ahead logging mode is a good fit for a local analyst and a resumable import. The application can be copied as a wheel without provisioning a service. Index maintenance participates in the same database transaction. Multiple independent writers, high fan-out query traffic and large semantic corpora would change the tradeoff.

The first production migration would separate immutable raw artifacts from derived passages, record a parser version, coordinate rate limits centrally, and move relational history to a server database with tested concurrent writes. Benchmark representative filings and multiple users before choosing a dedicated search service. The bundled synthetic test isolates parsing, indexing and lookup. It does not measure those deployment costs.
