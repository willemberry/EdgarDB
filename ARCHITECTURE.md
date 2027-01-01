# Architecture

EdgarDB is an embedded single-host financial disclosure store with an HTTP research service, not a distributed database. SQLite is the authoritative data store. The browser and Python SDK are clients of the same service; the CLI can operate directly on the database.

```mermaid
flowchart TD
    SEC[SEC submissions and primary documents] --> ING[Bounded discovery, download and normalization]
    CF[SEC Company Facts] --> MAP[Typed observations and accession evidence]
    ING --> TX[SQLite transactions]
    MAP --> TX
    TX --> DB[(WAL database: filings, passages, facts)]
    DB --> FTS[FTS5 BM25]
    DB --> VEC[Versioned feature-hash vectors]
    DB --> SNAP[Verified SQLite backup]
    SNAP --> ANN[Optional MiniLM + FAISS HNSW sidecar]
    FTS --> Q[Snapshot-consistent retrieval and financial queries]
    VEC --> Q
    ANN --> OFF[Experimental offline neural search]
    DB --> Q
    Q --> API[Bounded HTTP admission]
    API --> SDK[SDK and TypeScript research workspace]
    Q --> CLI[CLI]
```

## Storage and consistency

See [schema](docs/schema.md) for the version-2 layout. A filing is identified by accession; its digest differentiates unchanged and changed normalized passages. A write uses a transaction to maintain FTS triggers, passages and affected vectors together. Conflicting issuer identity is rejected rather than silently reassigned. Replay is idempotent. The migration sequence is versioned and rejects future schema versions. WAL permits readers alongside one writer; it does not make multiple independent writers scale. A nested read transaction provides a coherent cutoff across a financial statement, comparison or search. Pages across separate requests do not share a snapshot.

SQLite backup creates a consistent immutable database copy with a digest manifest. Verification detects accidental corruption, not hostile substitution of both data and digest. Snapshot directories are trusted local paths. FTS segment merging, incremental vacuum where configured, and passive checkpoints bound maintenance work; they are not a replacement for backups.

## Retrieval

- Strict lexical search uses FTS5 phrase/conjunction semantics. Ranked BM25 builds disjunctive token expressions; scores are ordered with deterministic tie breakers. Work depends on postings and filter selectivity, not simply document count.
- Persisted feature-hash vectors are normalized 256-dimensional floats. Exact batched cosine scan is O(Nd) time with bounded batch memory; partial coverage is surfaced. Reciprocal rank fusion combines independently ranked bounded lists, not raw incompatible scores.
- Candidate-bounded LSA is a separate experimental method. Large scopes rerank FTS candidates only; reported totals are not exhaustive matches.
- The optional pinned 384-dimensional quantized MiniLM encoder builds a sidecar bound to a verified snapshot. Exact cosine is a baseline; FAISS HNSW trades graph memory/build cost for approximate search. Filtering falls back to exact search over eligible vectors; HNSW is not advertised as exact for unfiltered queries. Incremental batches are recoverable, publication validates coverage and hashes, and mutable search configuration is serialized. The sidecar is trusted local input, not an untrusted upload format.

BM25 stays the recommended default ranked mode. See [BENCHMARKS.md](BENCHMARKS.md) for both positive and negative evaluation results.

## Resource and deployment model

HTTP dynamic reads have process-local FIFO admission (two active readers by default, bounded waiters and timeout); a busy service rejects excess work with 429 rather than opening unlimited competing SQLite reads. Rate limits are also process-local. Request sizes, page sizes, candidate sets and disclosure comparison text are bounded. A direct CLI or library caller bypasses HTTP admission. More worker processes multiply process-local limits; tune total capacity deliberately. No authentication or tenant isolation is provided. Bind to loopback; public operation requires an authenticated, isolated deployment design.

## Financial correctness

Facts retain concept, unit, dates, accession and source. Annual and quarterly flows are selected by fiscal context and filing availability, including derived quarter values only where operands are compatible. Financial cutoff uses filing dates (not intraday timestamps). A later Company Facts download may omit facts present in a prior vintage; only a captured snapshot proves what this local database knew at capture time. Missing values and units remain explicit. Primary filing text is heuristic extraction, not a complete XBRL or exhibit parser. See [financial conventions](docs/engineering.md) and [reconciliation evidence](BENCHMARKS.md).

## Further reading

[API](docs/api.md) · [Decisions](docs/decisions.md) · [Persistence and maintenance](docs/advanced.md) · [Release review](docs/release-readiness.md).
