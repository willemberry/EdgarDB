# Architecture decision records

## 001 · Keep the local index transactional

Accepted. A command-line tool and local web service share one SQLite database in WAL mode. FTS5 external-content tables and triggers give atomic document and index replacement. A numbered SQL migration is applied under a write lock. The single-writer constraint rules out independent ingestion workers. Evaluate PostgreSQL before operating a shared hosted service.

## 002 · Preserve filing vintages

Accepted. A fact is tied to an accession and a time interval. Comparisons select evidence separately for each side. This costs more reads than a single latest-value table. It preserves earlier observations when a new accession restates a number.

## 003 · Keep the browser client static

Accepted. The client renders API responses in strict TypeScript and ships in the Python wheel. Server-side page rendering would require an additional runtime without improving access to private local data. Commit the compiled asset and check it against tsc in CI.

## 004 · Bound local semantic search

Accepted for research. Use NumPy SVD over explicit small subsets. Larger subsets fail visibly. A persisted embedding index would require synchronization and model versioning. Introduce one only after evaluation on a larger independently judged corpus.

## RC2: bound service concurrency rather than weaken durability

Status: accepted for the release candidate. A measured high-reader workload showed severe contention and CPU amplification. Use a small process-local FIFO admission gate while preserving WAL, transaction boundaries and exact result semantics. Queuing adds latency under oversubscription; an explicit timeout and finite queue protect the service. The orchestrator must budget all worker processes; do not extrapolate this synthetic result to a distributed workload.

## RC2: keep neural search snapshot-bound and opt-in

Status: experimental. Pinned real-model inference and HNSW produce promising conditional FiQA results, but the evaluation is not a full SEC relevance study. Preserve BM25 as the default ranked mode, retain negative feature-hash results, and fall back to exact vector ranking when filters require it. Treat native index files as trusted local data. A manifest digest detects accidental corruption, not adversarial replacement.
