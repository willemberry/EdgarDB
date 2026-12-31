# Bounded local retrieval and index integrity

EdgarDB uses a two-stage retrieval pipeline. It preserves exact quoted-phrase
and conjunctive BM25 search while allowing semantic and hybrid search to run
against scopes larger than the former 1,500-passage refusal threshold.

## Query execution

1. Compile user terms into a parameterized FTS5 expression; apply issuer, form,
   section and filing-date filters to all candidate queries.
2. Probe the filtered scope with a 257-row limit. If there are at most 256
   passage/ticker rows, use the complete scope for latent retrieval.
3. Otherwise admit the best 256 conjunctive BM25 matches first; fill remaining
   slots from a disjunctive FTS query (deduplicated by passage ID and ticker).
   A large scope with no matching tokens has an empty candidate set.
4. Build a log-TF/smoothed-IDF matrix of at most 257 by 1,024 (including the
   query row). The dense matrix alone occupies at most about 2.01 MiB with
   float64, excluding temporary arrays, Python objects and SQLite.
5. Use exact SVD when the target rank plus oversampling spans the smaller
   dimension. Otherwise use a seeded Gaussian sketch, reduced QR, one power
   iteration and SVD of the compressed matrix. Maximum rank is 64; maximum
   sketch width is 80. For a matrix m by n with sketch width k, the dominant
   randomized stage is O(mnk + (m+n)k²), rather than full dense SVD.
6. Admit positive cosine scores above 0.05. Hybrid uses weighted reciprocal
   rank fusion, with lexical and latent lists independently ranked. Exact
   conjunctive results from admission are reused rather than running an
   identical FTS query again. Break score ties by passage ID and ticker.

The numerical stage is bounded independently of corpus size. FTS candidate
ranking still depends on the number of matching postings and filter
selectivity; it is not constant-time. Seeded computation is reproducible
within a numerical runtime, not guaranteed bit-identical across BLAS builds.
The model is query-local, not a persistent embedding index.

A SQLite savepoint groups the count and page for lexical mode, and pool and
lexical ranking for hybrid mode, into one read snapshot. The snapshot is
released before numerical processing (unless the caller already owns a
transaction). This avoids inconsistent counts/pages and unnecessarily pinning
WAL frames. Independent HTTP pages do not share a snapshot.

The response metadata distinguishes full-scope retrieval from FTS-candidate
retrieval. In the latter case, total is the number of ranked candidates,
not an exhaustive corpus count. A synonym-only passage with no matching
indexed tokens may not be admitted. Do not interpret this approach as
global semantic nearest-neighbor search, proven relevance improvement, or
an approximate nearest-neighbor vector index.

## Reproduce the scale test

From a checkout with the semantic extra installed:

```sh
OPENBLAS_NUM_THREADS=1 PYTHONPATH=. python benchmarks/retrieval_scale.py --passages 60000 --samples 15
```

The benchmark generates a seed-17 synthetic corpus with 60,000 passages,
200 filings and 20 fictitious issuers, using five topics and randomized
term noise. It opens a temporary local database, builds the index, warms each
query once, then times 15 serial calls per mode. See
[raw results](../benchmarks/retrieval_scale_results.json). Percentiles are
reported as indexed order statistics; p95 is effectively the maximum of 15
samples, so the estimates are coarse.

| Query | Lexical p95 | Hybrid p95 | Hybrid candidates |
|---|---:|---:|---:|
| supply chain | 35.884 ms | 64.200 ms | 256 |
| artificial intelligence | 21.046 ms | 65.857 ms | 256 |
| cybersecurity incident | 35.323 ms | 77.446 ms | 256 |

The previous system rejected semantic/hybrid scopes above 1,500 passages;
the new one executes on this 40-times-larger synthetic scope. This measures
capability at scale, not a 40× latency or relevance improvement. All three
lexical queries have 12,000 matches; hybrid returns 20 results from a
256-candidate pool. The synthetic corpus and short paragraphs are not the
previous real Apple ingestion workload. Network, rendering, hardware
variation and concurrent load are excluded. Relevance needs larger
independent judgments and recall measurements.

## Audit index consistency

```sh
edgardb audit-index
```

Run with ingestion paused, because the FTS5 integrity-check command requires
a writable connection. The command reports JSON for SQLite integrity,
foreign-key checks and FTS5 external-content consistency, plus stored row
counts. Successful checks exit 0; an unsuccessful report exits 1. It does not
attempt repair or mutate committed data. If the database cannot be opened or
read, the command can fail before emitting a complete report.

FTS5's rank=1 integrity-check compares index postings with the external
content table; a plain FTS row count cannot detect postings missing from
that table's index. The regression suite deliberately deletes postings without
deleting their content row and checks that the audit detects the mismatch.
