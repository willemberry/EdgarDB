# Changelog

## Unreleased — persistent research infrastructure

- Add versioned persistent vectors, captured snapshots, read-only vintage queries, and incremental compaction.
- Add ranked disjunctive BM25, independently judged FiQA evaluation, and verified million-passage synthetic ingestion and concurrent stress tests.
 
## Unreleased — scalable retrieval

- Add filter-aware, bounded semantic and hybrid retrieval over large corpora,
  seeded randomized SVD, stable ranking and per-query read snapshots.
- Expose candidate-scope metadata in the API and research UI.
- Add an offline 60,000-passage scale workload and an index audit CLI.

## Unreleased engineering changes

- Add bounded SEC ingestion and 6-K support, isolate per-issuer recovery and validate a live 100-filing run.
- Read one database snapshot per API request, expose paginated SDK results and identify sample data earlier.
- Lock browser dependencies and check Python compatibility and dependency advisories in CI.

## 0.9.0 · Unreleased

- Added issuer discovery, date-bounded SEC imports, accession recovery and SQLite FTS5 indexing.
- Added point-in-time observations, quarterly flow derivation and financial evidence links.
- Implemented passage search, optional latent retrieval, rank fusion and section comparison.
- Added the browser workspace, SDK, CLI, Docker configuration and reproducible local evaluation.

See [validation gates](docs/validation.md) for the remaining work before 1.0.
