> Historical RC1 evidence. For current RC2 results, see [benchmarks](../BENCHMARKS.md) and [release readiness](release-readiness.md).

# EdgarDB 1.0.0rc1 — release candidate evidence

**Not a stable release.** This branch descends from the head of stacked PR #3, which contains #2 and #1, preserving their history. The default branch and original PRs are unchanged. No additional paid service was used.

## Architecture

```mermaid
flowchart TD
    SEC[SEC submissions, HTML, Company Facts] --> B[Bounded single-writer ingestion]
    B --> S[(SQLite WAL: filings, passages, facts)]
    S --> F[FTS5 postings via triggers]
    S --> H[Versioned signed-logTF vectors]
    F --> R[Disjunctive ranked BM25]
    H --> V[Exact feature-hash cosine]
    R --> U[Weighted RRF candidate union]
    V --> U
    S --> P[Checksum SQLite snapshot]
    P --> E[Optional local pinned MiniLM encoder]
    E --> D[(Resumable embedding staging DB)]
    D --> A[FAISS HNSW + exact oracle]
    A --> T[Atomic snapshot-bound artifact publication]
    S --> Q[Point-in-time financial observations]
```

Previous implementation: conjunctive lexical, bounded local SVD retriever and conjunctive/SVD hybrid; persisted 256-dimensional signed feature hashes and captured SQLite snapshots. The new opt-in fusion has two independently generated channels with explicit bounded pools, ranked OR lexical admission, deterministic deduplication by passage/ticker ID, weighted reciprocal rank fusion and per-channel rank provenance. The existing modes remain available. Strict lexical retains exact-phrase and AND behavior. Ranked BM25 is the recommended general ranked mode; do not infer improvement from adding a channel.

RRF score is w/(60 + lexical rank) + (1-w)/(60 + vector rank), with missing-channel contributions zero. Each channel yields at most K candidates, union at most 2K. FTS posting work depends on term frequency and selectivity. Exact hash search is O(Nd + N log K) in the eligible scope, batched memory O(Bd+K). Fusion sorting is O(K log K), no cross-channel score-scale assumption. Snapshot-consistent candidate generation prevents mixing database vintages within a query. Full pagination is not snapshot-stable across independent HTTP requests.

## Independently judged retrieval

BEIR FiQA community financial Q&A, not SEC filings. Archive SHA-256: `32c7df99ed21252fdfb2cf3f5673502a8d245ee0c44c4a133570d92ce2b3ad02`. Development: 80 topics sampled from published dev qrels (seed 7001), candidate pools 50/100 and lexical weights .75/.9/.97. Selected pool 50, weight .97 before evaluation; development nDCG@10 .206946 vs ranked .206697. Identical first-32-token normalization across channels. No tuning on test. Earlier runs examined two 100-topic test subsets; 448 remaining topics were unexamined. All 648 test topics are also reported separately.

| Untouched 448 topics | Ranked BM25 | Vector | Frozen RRF |
| --- | ---: | ---: | ---: |
| nDCG@5 | .213350 | .033629 | .209827 |
| nDCG@10 | .236403 | .039263 | .232886 |
| nDCG@20 | .258957 | .048766 | .255970 |
| Recall@10 | .299521 | .053108 | .297475 |
| Recall@50 | .456104 | .112832 | .456104 |
| Recall@100 | .523748 | .134038 | .465500 |
| MRR@10 | .294721 | .056580 | .288529 |
| Candidate recall | .523748 | .134038 | .465500 |
| p50 ms | 168.699 | 129.138 | 303.200 |
| p95 ms | 286.983 | 198.903 | 473.656 |
| p99 ms | 345.169 | 220.226 | 551.456 |

Fusion time is sum of separately measured full channel calls plus fusion (not a single end-to-end API measurement). The dev-selected pool of 50 limits candidate recall and uses a different window than BM25@100. Paired nDCG@10 difference -0.003517; 95% percentile bootstrap interval [-0.008125, 0.000812], 22 wins/395 ties/31 losses. No credible improvement. All 648: .234585 ranked, .038045 vector, .232168 fusion. Earlier strict lexical and SVD hybrid results are preserved, but their 100-topic results are not directly comparable to the 448-topic table.

57,638 passages; 6.935 s lexical ingestion + 6.077 s hash sync; 166,907,904-byte database; 70,952 KiB peak RSS on Linux. Concurrent system activity during measurements and warm caches limit performance generalization. See [summary](../benchmarks/fusion_rc_results.json) and all three raw per-query TSV files. Reproduce:

```sh
python -m pip install '.[semantic]'
curl -fL https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/fiqa.zip -o /tmp/fiqa.zip
OPENBLAS_NUM_THREADS=1 PYTHONPATH=. python benchmarks/evaluate_fusion.py /tmp/fiqa.zip --raw /tmp/fusion.tsv
edgardb vector-sync
edgardb search 'debt liquidity' --mode ranked
edgardb search 'debt liquidity' --mode fusion --pool 50 --weight 0.97
```

## Experimental neural ANN

The optional implementation uses the Apache-2.0 model [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/1110a243fdf4706b3f48f1d95db1a4f5529b4d41), pinned revision, quantized AVX2 ONNX, 384 dimensions, masked mean pooling, L2 normalization, 128-token truncation. This general-purpose lightweight model is a candidate, not a validated financial model. No relative quality comparison to other neural models has been performed. Dependencies are optional; no model weights are bundled or downloaded automatically. ONNX telemetry is disabled before constructing a session. CPU prerequisites: x86 AVX2 for this exact quantized artifact. See source model card for licensing and limitations; dependency licenses belong to their respective projects.

The immutable snapshot is the generation identity; staged embeddings commit in batches, can resume, and never serve queries. Build a full graph (HNSW M=32, efConstruction=120) from the stored vectors, then publish its SQLite database, graph and checksum manifest together. Exact cosine is the correctness oracle and the fallback for metadata filters. No live incremental HNSW mutation; refresh/deletion requires a new captured snapshot and index generation; no historical version reconstruction. The graph requires O(N(d+M)) memory during build and loading. HNSW query work is data-dependent rather than guaranteed sublinear. Single builder per destination and single-thread use per loaded index are required. Artifact checksums detect accidental corruption, not authenticity. Only load trusted local artifacts; no remote FAISS index deserialization.

Locally the quantized model and tokenizer checksums were verified, and actual-model evaluation began, but the environment rejected an incidental telemetry connection to a Microsoft endpoint. The run did not produce complete numerical results. A safer telemetry-disabled attempt did not yield recorded results either. No ANN recall/latency or neural relevance claim is made. Offline deterministic-encoder tests verified exact/ANN score parity on the fixture, interrupted publication recovery, rejection of changed source, corrupt artifact and wrong model; real model benchmark remains a release blocker.

```sh
python -m pip install '.[neural]'
mkdir -p /tmp/minilm
base=https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/1110a243fdf4706b3f48f1d95db1a4f5529b4d41
curl -fL "$base/onnx/model_quint8_avx2.onnx" -o /tmp/minilm/model.onnx
curl -fL "$base/tokenizer.json" -o /tmp/minilm/tokenizer.json
edgardb snapshot-create /tmp/vintage
python -m edgardb.neural --model /tmp/minilm --snapshot /tmp/vintage --index /tmp/ann build --max-new 100
python -m edgardb.neural --model /tmp/minilm --snapshot /tmp/vintage --index /tmp/ann build
python -m edgardb.neural --model /tmp/minilm --snapshot /tmp/vintage --index /tmp/ann search 'debt liquidity' --exact
OPENBLAS_NUM_THREADS=1 PYTHONPATH=. python benchmarks/neural_ann.py /tmp/fiqa.zip --model /tmp/minilm --sizes 500 2000
```

## SEC live ingestion and temporal integrity

Earlier verified Apple-only run: 100 live filings, 57,987 genuine passages, 97.1 s, five FY2024 observations reconciled against the primary 10-K. The earlier million-passage run is synthetic, not live SEC. No new live ingest occurred: this environment lacks an authorized real contact for the SEC User-Agent. The new benchmark defaults to a cross-industry 20-issuer cohort, 50 new filings per issuer, bounded dates/forms and per-issuer resume. Existing submissions/Company Facts are re-fetched; committed primary documents are skipped on retry. It records separate retrieval, parse (including normalization/segmentation), fact extraction and persistence (including FTS updates) durations; overlapping request sums are not wall time. Counts are observed, not targets. For authorized use only:

```sh
# Set SEC_USER_AGENT locally to your organization and real contact email.
# Do not commit it or run simultaneous ingestion processes.
SEC_RPS=3 PYTHONPATH=. python benchmarks/live_multiissuer.py --execute --database /tmp/sec-live.sqlite --events /tmp/sec-events.jsonl --per-issuer 50
```

Metadata-only refresh now updates filing dates/form/source URL without unnecessarily destroying passage IDs and vectors. Issuer conflict on existing accession fails before mutation. Refresh with invalid content rolls back filing, FTS and persisted vectors together. Filing dates support availability cutoff but do not encode intraday acceptance. Company Facts is a current upstream view; corrections to the same accession, omissions and text refresh can alter current results. Captured immutable snapshots preserve observed dataset vintages and cannot recover missing earlier vintages. No claim of time-travel beyond recorded evidence.

The SEC judgment evaluator accepts an explicit user/external judgment JSON, binds exact accession, section and normalized passage SHA-256 to a verified frozen snapshot, checks label presence and records dataset identity. Example schema in `benchmarks/evaluate_sec_qrels.py`. No new independent SEC-specific labels were obtained, so no SEC relevance score is claimed.

## Mixed workload and fault injection

Earlier 1M synthetic ingestion is preserved separately. New run: 10,000 generated passages plus bundled demonstration data, one writer, ranked/fusion/vector/financial requests, five 8-second stages. Snapshot verified and FTS/foreign-key/SQLite audit succeeded after every level. Vector coverage reconciled at every level. Total 5,070 successful reads, 198 writer batches, 0 observed errors.

| Readers | Read queries | QPS | Writer batches |
| ---: | ---: | ---: | ---: |
| 1 | 3887 | 485.687 | 70 |
| 10 | 350 | 42.986 | 54 |
| 25 | 283 | 32.980 | 36 |
| 50 | 297 | 28.538 | 24 |
| 100 | 253 | 25.542 | 14 |

Throughput declines markedly under thread/SQLite contention; this is neither service latency nor production scalability. Peak RSS 312,644 KiB. Per-mode p50/p95/p99 and sampled WAL growth: [raw summary](../benchmarks/stress_rc_results.json). Reproduce sustained longer runs and optional 250 readers with `OPENBLAS_NUM_THREADS=1 PYTHONPATH=. python benchmarks/stress_release.py --seconds 60 --readers 1 10 25 50 100 250`. The measured stages were 8 s, so long-duration soak, process-kill and 250-reader gates remain pending. Tests cover rollback, resume, corrupted artifacts, source mismatch and interrupted snapshot/index publication. No power-loss durability guarantee.

## Release gates

| Gate | Status |
| --- | --- |
| Existing stack integrated and release CI green | Integrated on branch; remote CI and required review not yet established |
| Hybrid evaluated vs strong BM25 | Measured, no improvement; BM25 recommended |
| Persistent neural retrieval and ANN benchmarked | Experimental implementation + offline tests; real-model quantitative benchmark incomplete |
| Multi-issuer real SEC ingestion | Harness implemented; authorized contact/live run pending; earlier 100 Apple filings only |
| Integration, integrity, concurrency, recovery | 51 tests, 90% line coverage, synthetic progressive stress with zero observed errors; long soak/process crash/browser/Docker/matrix/audits pending or CI |
| Independent human technical review | Not done; [reviewer guide](reviewer-guide.md) |

Do not ship stable v1.0 until all gates are fulfilled. The Python package is labeled 1.0.0rc1 only. No tag or release issued.
