# Persistent retrieval, captured vintages and maintenance

## Persistent vectors

```sh
edgardb vector-sync --max-passages 10000 --batch-size 256
edgardb search 'supply chain risk' --mode vector --ticker AAPL
edgardb search 'why do companies issue debt' --mode ranked
```

Schema v2 adds a row-per-passage vector table, with an enforced model ID and
1,024-byte embedding length. V1 databases migrate in place without rewriting
existing filings or observations. New databases enable incremental auto-vacuum
before schema creation; legacy database page layout is unchanged.

The deterministic encoder hashes casefolded Unicode terms with BLAKE2b into
256 signed coordinates, applies log term frequency, then L2-normalizes to
little-endian float32. It uses no external model or API. Hash collisions and
lack of learned semantics limit quality. The design is deliberately a small
persistent retrieval baseline rather than a neural vector database.

Vector sync selects missing passage IDs in ascending order and commits each
bounded batch in an IMMEDIATE transaction. A refresh deletes the old passage
and cascades to its vector; direct body/section updates refresh FTS postings
and invalidate the vector in the same transaction. Next sync resumes missing
rows, without recalculating valid vectors. Run one writer; a background index
scheduler is not included. Changes arriving after sync may be unindexed.

Vector search uses filtered SQLite rows and streams at most 512 BLOBs per
batch into a NumPy matrix. It calculates cosine similarity exactly for the
stored vectors and retains the best requested window with a bounded heap.
Scores must be positive to qualify. Sorting is by score, passage ID, ticker;
only page winners fetch passage metadata. A query uses O(Nd) arithmetic and
O(Bd + k) ranking memory for N indexed passage/ticker rows, dimension d,
batch size B and requested window k. The maximum window is 10,000 (each page
at most 100). This is a full scan, **not HNSW or ANN**; latency grows with
indexed scope. Vector coverage reports the number of eligible and indexed
rows under the same snapshot. Partial coverage is explicitly disclosed in
the API and UI, not silently treated as complete. The model uses lexical
features and may return false positives from collisions.

Strict lexical mode remains conjunctive; the ranked mode uses disjunctive
BM25 for natural-language queries, retaining exact match counts over terms.
Other modes reject quoted queries; use lexical mode for exact phrases.
Existing hybrid/LSA behavior is unchanged.

## Captured point-in-time database vintages

```sh
edgardb snapshot-create snapshots/2027-01-15
edgardb snapshot-verify snapshots/2027-01-15
edgardb --snapshot snapshots/2027-01-15 financials AAPL --as-of 2025-12-31
edgardb --snapshot snapshots/2027-01-15 search 'risk' --mode lexical
```

A snapshot uses SQLite's online backup API to capture a consistent copy of
the database, including passages, facts, FTS index and any persisted vectors.
A temporary sibling directory is populated and verified before publication.
The manifest contains capture start/completion timestamp, SHA-256, size,
schema version and table counts. The destination must not exist.
Snapshot query commands verify the checksum and use a read-only connection.
They reject write commands; no live journal files are accepted. SHA-256 is a
corruption check, not authenticity or protection from a party able to change
both the file and manifest.

The captured vintage is an observed database state within its capture
interval. Filing-date cutoffs still select reported observations within that
vintage. They do not reconstruct historical states not captured at the time,
prove intraday availability, or make refreshed SEC facts historically exact.
Retain snapshots over time for reproducibility. No automatic retention,
remote replication or historical backfill of vintages is implemented.

## Incremental compaction

```sh
edgardb compact-index --merge-pages 128 --vacuum-pages 128
edgardb audit-index
```

This requests FTS5's incremental positive merge command, performs incremental
vacuum only when the database was created with incremental auto-vacuum,
and requests a passive WAL checkpoint. Reports include page and free-list
counts and checkpoint results. Budgets are limited to 4,096 pages; FTS merge
work is a request, not a hard wall-clock bound. It does not run full VACUUM or
OPTIMIZE, rebuild the index, delete documents, force checkpoint readers out,
or enable vacuum on legacy databases. Run when writes are idle.

## One-million-passage benchmark

```sh
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 python benchmarks/million.py --passages 1000000 --readers 8 --queries 10
```

[Raw results](../benchmarks/million_results.json) use 100 fictitious issuers,
1,000 deterministic synthetic filings and simple topic strings. It measures
preconstructed text persistence and FTS indexing, not SEC networking, HTML
parsing or one million vector embeddings.

- 1,000,000 passages in 19.654 seconds (50,881 passages/s).
- SQLite, foreign-key and external-content FTS checks passed; an exact
  conjunctive count reconciled to the generator.
- Eight query readers and one writer start from a barrier. Eighty filtered
  lexical queries check exact counts and page/filter consistency while the
  writer appends 200 unrelated passages. 0 errors, 26.77 queries/s, p95
  426.053 ms, p99 494.127 ms. Post-run integrity audit passed.
- Final on-disk database: 152,023,040 bytes (including the additional writes).

This is a short local stress smoke test on one environment, not a
production concurrency SLA. Real SEC documents and mixed workloads can be
larger, less repetitive and more expensive.

## Independent financial retrieval evaluation

Use the public [BEIR FiQA dataset](https://huggingface.co/datasets/BeIR/fiqa)
and its [published judgments](https://huggingface.co/datasets/BeIR/fiqa-qrels)
(CC BY-SA 4.0). The archive is downloaded separately, not committed. See
Maia et al., *WWW'18 Open Challenge: Financial Opinion Mining and Question
Answering*, and Thakur et al., *BEIR: A Heterogeneous Benchmark for Zero-shot
Evaluation of Information Retrieval Models* (2021), arXiv:2104.08663.

```sh
curl -fL https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/fiqa.zip -o /tmp/fiqa.zip
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 python benchmarks/evaluate_fiqa.py /tmp/fiqa.zip --queries 100 --offset 0 --modes lexical hybrid vector
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 python benchmarks/evaluate_fiqa.py /tmp/fiqa.zip --queries 100 --offset 100
```

Archive SHA-256: `32c7df99ed21252fdfb2cf3f5673502a8d245ee0c44c4a133570d92ce2b3ad02`.
The full 57,638-document corpus is indexed in a separate temporary database;
each answer is a passage, with original document IDs mapped for scoring.
Every evaluated query uses the same first 32 normalized tokens. Rankings are
compared to the archived test qrels, using macro nDCG@10, recall@10 and MRR@10.
The first 100 of 648 test topics were sampled with seed 2027 and used as an
exploratory run. A disjoint 100-topic confirmation subset uses the remaining
IDs shuffled with seed 2028. No labels were generated by the project.

The [exploratory results](../benchmarks/fiqa_results.json) exposed the
strict conjunctive baseline's poor natural-language recall: nDCG@10 was
0.0000 strict lexical, 0.0731 hybrid and 0.0405 feature-hash vector. This
motivated a separately exposed ranked BM25 mode. Results are not cherry-picked
as a claim that persistent hashing improves relevance. FiQA contains community
financial Q&A, not SEC filings, and incomplete judgments should be interpreted
accordingly. The dataset does not validate the accuracy of extracted financial
facts.

### Disjoint confirmation results (100 queries)

| Retrieval | nDCG@10 | Recall@10 | MRR@10 |
|---|---:|---:|---:|
| Strict lexical AND | 0.009653 | 0.010000 | 0.021250 |
| Bounded hybrid | 0.106318 | 0.137500 | 0.123095 |
| Persistent signed-hash vectors | 0.030126 | 0.043611 | 0.040929 |
| Ranked disjunctive BM25 | 0.242062 | 0.291968 | 0.297552 |

[Raw confirmation results and query IDs](../benchmarks/fiqa_confirmation.json).
The confirmation run indexed all 57,638 answer vectors; corpus indexing plus
vector construction took 13.315 seconds in the measured environment. These
are separate from the million-passage ingestion timings. Disjunctive BM25
performed best on this evaluation subset, while the simple persistent vector
baseline underperformed hybrid, so do not present it as a relevance upgrade.
No performance claim about SEC queries follows from FiQA. Report both
exploratory and confirmation results rather than hiding the weak baseline.

## Verified restore

Use `edgardb snapshot-restore /trusted/vintage /private/unused.db`. Pause writers, use an operator-owned directory on a filesystem supporting hard links and reserve at least the entire database size plus temporary audit space. Restore verifies the source and private copy, audits SQLite, foreign keys and FTS, switches the copy to WAL and publishes with a no-overwrite hard link. It refuses existing destinations and journal files. Keep the original snapshot. A power failure can still lose a directory entry and process termination can leave private staging files. This does not restore separate FAISS indexes or the decoded source cache.

A 20-issuer restore initially failed when temporary storage filled. No database appeared at the requested destination. After relocating completed artifacts to a larger filesystem, the same snapshot restored in 7.251 seconds including integrity checks. See [counts and source digest](../research/restore.json).
