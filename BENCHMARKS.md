# Benchmarks

## Follow-up evidence and limits

The [final observed summary](research/final-summary.json) covers 60 CIKs, 5,230 genuine primary filings and 3,294,557 passages. The last batch's raw event log was lost when the workspace disconnected. The largest preserved event set covers [40 issuers](research/expanded.json), 3,731 filings and 2,389,971 passages. The [first 20 issuers](research/cohort.json) include historical XOM and have a [detailed reconciliation](research/reconciliation.json). Six selected values matched. No population-wide numeric audit was performed.

Full FiQA covered 57,638 documents and 648 test topics. [Neural evaluation](research/full/metrics.json), [Tantivy results](research/full/tantivy.json), [paper](research/PAPER.md) and [commands](research/REPRODUCE.md) give the current scope. Historical experiments below retain their original results.

The two-hour fixed-corpus attempt was interrupted before the report was written. The longest documented completed soak remains 30 minutes. Inspect rejection counts in [the open-loop sweep](research/scheduled.jsonl). A cap of 500 requests allowed only two active SQL readers.

Evidence for 1.0.0rc2, measured 2026-12-31 in a shared Linux execution environment unless explicitly marked historical. Results are workloads, not service-level guarantees. No synthetic passage is counted as a genuine SEC passage. Raw measurements are in [benchmarks/rc2](benchmarks/rc2/); earlier evidence remains in [benchmarks](benchmarks/) and [RC1 report](docs/release-candidate.md).

## Real-model retrieval

The pinned quantized all-MiniLM-L6-v2 model (revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, 384 dimensions, mean pooling, 128-token maximum) executed actual inference. File digests are pinned in [neural.py](edgardb/neural.py). ONNX Runtime telemetry is disabled and the Linux benchmark launcher denies network socket creation, connection and send syscalls before model import; it verifies denial. Runtime: Python 3.12.16, NumPy 2.3.5, ONNX Runtime 1.20.1, tokenizers 0.20.3, FAISS CPU 1.9.0.post1. These are the measured runtime versions, not a dependency lock or a security endorsement.

**FiQA conditional relevance evaluation:** a seeded uniform 8,000-document subset of the independent BEIR FiQA dataset; original relevance judgments restricted to sampled documents. Topics with no sampled relevant passage are excluded explicitly. Development: 80 eligible published train topics, selecting RRF lexical weight .25 from four candidates. Validation: 141 of 500 published dev topics; held-out for this model-selection run: 190 of 648 published test topics. The latter published test split was used for earlier feature-hash experiments, not used to select this run's parameters. Fixed pool 100, requested HNSW efSearch 64, implementation raises it to 100 for 100 candidates. No weight changes after validation/test.

| Test method | nDCG@10 | MRR@10 | Recall@10 | Recall@100 | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ranked BM25 | .334378 | .308855 | .459298 | .685088 | 42.042 | 66.649 | 82.979 |
| MiniLM exact | .440431 | .417870 | .566667 | .855263 | 23.608 | 35.197 | 45.654 |
| MiniLM HNSW | .440431 | .417870 | .566667 | .855263 | 5.218 | 7.784 | 11.878 |
| BM25 + MiniLM RRF | .463163 | .432584 | .608772 | .855263 | 47.638 | 73.280 | 88.853 |

Validation nDCG@10: .330128 BM25, .534890 exact/HNSW, .520717 fusion. HNSW overlap with exact top 10: 1.0 on held-out, .988895 at 100. Neural build (including batched encoding, persistence and HNSW) took 78.001 s, 102.562 passages/s, sidecar 30,959,835 bytes, process peak RSS 434,388 KiB; lexical database build 1.007 s. Query timings include encoding/metadata; fusion sums two separately measured channel times and is not a measured HTTP end-to-end request. [Aggregate metrics and train grid](benchmarks/rc2/neural-relevance.json), [per-query scores and latencies](benchmarks/rc2/). All 331 validation and test topic records retained; train grid aggregate only. Post-hoc paired topic bootstrap (10,000 resamples, seed 7102): exact/HNSW minus BM25 nDCG@10 +.106053, 95% percentile interval [.046509, .165764]; RRF minus BM25 +.128785 [.079977, .177560]. Conditional sample only, not used to tune. [Bootstrap](benchmarks/rc2/neural-bootstrap.json). Reproduce with `python benchmarks/bootstrap_neural.py benchmarks/rc2/neural-relevance-raw-*.jsonl`.

**Limitations:** conditional qrels exclude many questions and are not full-corpus or SEC filing relevance. No confident conclusion across all financial research tasks. Earlier **full-corpus** FiQA on 57,638 passages and 448 previously unexamined test topics found BM25 .236403 versus feature-hash fusion .232886 nDCG@10 ([negative result](benchmarks/fusion_rc_results.json)). Do not compare those absolute numbers to conditional scores above. BM25 remains recommended; neural/HNSW is experimental and offline. A full-corpus neural run, independently judged SEC queries, reruns across hardware, and independent human review remain required for broader claims.

### HNSW approximation sweep

40 query texts per size, no relevance judgments in this experiment. Recall here is exact cosine top-10 overlap rather than semantic relevance. Exact and ANN measurements include encoder and metadata time.

| Passages | efSearch | ANN overlap@10 | ANN p95 ms | ANN p99 ms | Exact p95 ms |
|---:|---:|---:|---:|---:|---:|
| 500 | 16 | .9700 | 5.430 | 6.106 | 6.651 |
| 500 | 64 | 1.0000 | 4.796 | 81.073 | 6.651 |
| 500 | 128 | 1.0000 | 9.517 | 14.521 | 6.651 |
| 2,000 | 16 | .9675 | 4.008 | 4.349 | 12.063 |
| 2,000 | 64 | 1.0000 | 4.211 | 4.575 | 12.063 |
| 2,000 | 128 | 1.0000 | 4.507 | 5.557 | 12.063 |

Build 500/2,000: 4.993/20.977 seconds, artifacts 1,944,298/7,748,507 bytes. Resumed at 32 embeddings and verified filtered exact fallback in both sizes. Peak process RSS 332,480 KiB. Preserve the 81.073 ms tail outlier rather than remove it. [Summary](benchmarks/rc2/neural-ann.json) · [240 per-query records](benchmarks/rc2/neural-ann-raw.jsonl).

Reproduction, after obtaining the public BEIR FiQA archive and the pinned model files in a local directory; archive SHA-256 `32c7df99ed21252fdfb2cf3f5673502a8d245ee0c44c4a133570d92ce2b3ad02`. The model hash check fails closed. See [historical evaluation instructions](docs/release-candidate.md) for upstream sources. On Linux with libseccomp:

```sh
python -m pip install ".[neural]"
OPENBLAS_NUM_THREADS=1 PYTHONPATH=. python benchmarks/offline_linux.py benchmarks/neural_ann.py /path/fiqa.zip --model /path/model --sizes 500 2000 --queries 40 --raw ann.jsonl
OPENBLAS_NUM_THREADS=1 PYTHONPATH=. python benchmarks/offline_linux.py benchmarks/evaluate_neural.py /path/fiqa.zip --model /path/model --work /path/new-work --raw relevance.jsonl --size 8000
```

## Concurrent mixed workload

10,000 generated passages plus bundled demo data, mixed ranked, vector, fusion and financial reads, concurrent incremental ingestion, compaction and verified snapshot generation. Each level is initialized from the same deterministic seed database. This is an in-process benchmark of the service admission strategy, not HTTP throughput; the unbounded comparison uses the same implementation with no gate. Six-second target measurement stages, sequential runs on shared hardware while other work was ongoing (not isolated machine-level causality). Every stage completed with zero observed errors, SQLite/foreign key/FTS integrity true, complete expected feature-hash vector coverage.

| Readers | Unlimited QPS | Two FIFO slots QPS |
|---:|---:|---:|
| 1 | 448.151 | 386.802 |
| 10 | 35.955 | 402.274 |
| 25 | 35.480 | 388.665 |
| 50 | 33.299 | 337.190 |
| 100 | 28.902 | 304.536 |
| 250 | 28.064 | 269.417 |

At 100 readers ~10.5x higher throughput; measured CPU time 17.765 to 9.102 s. At 250 readers ~9.6x, CPU time 35.969 to 9.151 s. Queue p95 roughly 612 ms and 1,402.5 ms respectively. Single-reader throughput decreased. This supports contention/oversubscription as a bottleneck, not an attribution of all cost specifically to SQLite locks or the GIL. No changes to transaction durability were needed. Admission deliberately trades bounded waiting and potential 429s for reduced amplification.

Replicate at 100 readers, ten-second target: 24.556 vs 405.930 QPS (325 vs 4,158 queries); CPU 27.254 s unbounded vs 16.159 s bounded. Both had no errors and integrity passed. Unbounded fusion p95 8,886.645 ms vs bounded 332.746 ms, including queue time. This does not imply performance at arbitrary corpus sizes. See per-mode latency, RSS, WAL, database size, maintenance and writer statistics in the raw [unbounded](benchmarks/rc2/stress-replicate-unbounded.json) and [bounded](benchmarks/rc2/stress-replicate-bounded.json) reports.

A 60-second 100-reader bounded run completed 21,748 reads and 506 writer batches, zero observed errors, complete vector coverage (15,073/15,073) and integrity checks passed. [Raw](benchmarks/rc2/stress-soak60.json). A separate five-minute 100-reader bounded soak completed 124,574 reads (414.776 QPS), 2,455 writer batches, zero observed errors and verified integrity with 34,563/34,563 vectors. Queue p95 284.448 ms, peak sampled RSS 326,088 KiB, start/end RSS 54,244/299,480 KiB, final database 51,912,704 bytes, maximum sampled WAL 15,445,912 bytes. RSS grew alongside data/cache growth; a sustained plateau/leak conclusion is not justified. [Raw five-minute run](benchmarks/rc2/stress-soak5m.json). Run a longer soak on dedicated hardware before production claims.

```sh
PYTHONPATH=. python benchmarks/stress_release.py --readers 1 10 25 50 100 250 --seconds 6 --slots 0
PYTHONPATH=. python benchmarks/stress_release.py --readers 1 10 25 50 100 250 --seconds 6 --slots 2
PYTHONPATH=. python benchmarks/stress_release.py --readers 100 --seconds 1800 --slots 2
```

The last command is the proposed 30-minute gate, not a completed measurement. The historical million-passage synthetic indexing evidence (19.654 seconds) remains separate in [million_results.json](benchmarks/million_results.json).

## Genuine SEC corpus

The bounded cohort, date range, event timings, and original-statement reconciliation are described below. The dedicated database contains no bundled demo records. Company Facts observations can refer to filings outside the selected primary-document corpus; a structural accession check is not a numeric audit of every line item.

Reproduce only after authorizing a real SEC User-Agent and verifying fair-access limits. Set `SEC_USER_AGENT` in the environment, not the repository. Default three requests/s, one writer.

```sh
SEC_RPS=3 PYTHONPATH=. python benchmarks/live_multiissuer.py --execute --database /path/sec.sqlite --events /path/events.jsonl > /path/summary.json
PYTHONPATH=. python benchmarks/reconcile_live.py /path/sec.sqlite > /path/reconciliation.json
```

Use the same database to resume a partial run. Each issuer is capped at 50 supported primary filings (20 issuers, 2020–2025); on SEC denial or exhausted rate-limit retry budget stop rather than evade. Earlier Apple-only baseline: 100 genuine filings, 57,987 passages and five selected financial values ([historical report](docs/validation.md)). The million generated passages are not live data.

### Completed run

**950 genuine filings, 612,412 normalized passages**, 20 issuer identities with Company Facts, 19 with primary filings; zero sample filings. 19 issuers reached 50 filings; XOM mapped to CIK 2115436 (ExxonMobil Holdings Corp) in the retrieved SEC directory and returned no qualifying documents during 2020–2025. The benchmark does not silently substitute a different issuer or CIK. The 1,000-filing and one-million-genuine-passage targets were not met. An explicit, verified historical issuer mapping or revised date window is required to close that gap. Corpus is biased toward recent 8-Ks, not a statistically representative financial-document sample.

| Form | Filings |
|---|---:|
| 10-K | 55 |
| 10-K/A | 1 |
| 10-Q | 190 |
| 10-Q/A | 1 |
| 8-K | 687 |
| 8-K/A | 16 |

Elapsed 1,241.5 s (20.69 min); 1,037 request attempts, zero retries, three requests/s ceiling. Main DB 200,290,304 bytes after checkpoint; peak process RSS 207,884 KiB. Retrieval phase sum 3,037.948 s, normalization/parsing 91.224 s, persistence 25.852 s, Company Facts extraction 0.089 s. Timings overlap, so retrieval/request totals are not wall time. SQLite integrity, foreign keys and FTS posting integrity passed. [Summary](benchmarks/rc2/sec-live.json) and all 970 event records in [the artifact directory](benchmarks/rc2/). SEC contact was supplied only to the request process environment, not included here. The benchmark was started before the final normalization/read-path hardening; raw evidence remains unchanged.

### Original-statement reconciliation and provenance

Six selected observations across five issuers matched the normalized original primary financial statement table and accession-linked API value.

| Issuer, statement period | Metric | USD |
|---|---|---:|
| AAPL 2025-09-27 | Revenue | 416,161,000,000 |
| AAPL 2025-09-27 | Net income | 112,010,000,000 |
| MSFT 2025-06-30 | Revenue | 281,724,000,000 |
| NVDA 2025-01-26 | Revenue | 130,497,000,000 |
| AMZN 2024-12-31 | Assets | 624,894,000,000 |
| GOOGL 2024-12-31 | Revenue | 350,018,000,000 |

All six selected earlier-cutoff checks excluded later provenance. Of 41,724 Company Facts observations, 7,354 match a downloaded primary accession, 34,370 are outside the intentionally bounded primary corpus. **One structural anomaly**: Walmart CIK 104169, accession 0001193125-12-134679, cash, filed 2012-03-27 but period end 2012-12-31. This is retained in the raw audit. Hardened ingestion rejects end-after-filed; an additional regression verifies legacy read filtering excludes impossible dates without deleting history. No claim that every monetary value has been independently reconciled, or all data anomalies are resolved. [Raw reconciliation, original row evidence and URLs](benchmarks/rc2/financial-reconciliation.json).

### Actual ranked search on the genuine corpus

SQLite backup of the completed live database, single warm reader, first 20 passages and exact match count, 3 warmups and 20 timed repetitions per query. No HTTP transport.

| Query / filter | Exact matches | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|
| supply chain / 10-K | 1,203 | 9.798 | 11.318 | 12.132 |
| liquidity capital resources / all | 14,435 | 46.937 | 53.104 | 54.383 |
| artificial intelligence / MSFT | 79 | 2.783 | 3.951 | 4.454 |
| risk factors / 10-Q | 26,211 | 82.829 | 90.113 | 95.185 |

[Raw samples](benchmarks/rc2/live-query.json). Reproduce against a paused database or verified backup: `PYTHONPATH=. python benchmarks/live_queries.py /path/sec.sqlite`. This rank-and-count workload depends on query selectivity and corpus size.

## Follow-up 30-minute run

[Raw report](research/soak.json). Started on RC2 commit 71ab8f8, before the subsequent research extensions. This supersedes the earlier duration gap. Run from the repository root with `OPENBLAS_NUM_THREADS=1 PYTHONPATH=. python benchmarks/stress_release.py --readers 100 --slots 2 --seconds 1800`.

The generated mixed workload ran for 1,800.282 seconds, with 782,498 reads (434.653 QPS), 11,475 writer batches, zero observed errors and complete 124,763/124,763 vector coverage. Final integrity passed. Ranked p50/p95/p99 including queueing was 226.339/284.935/337.600 ms. Queue p95 was 278.163 ms. Writer p95 was 101.308 ms. The database reached 187,621,376 bytes and peak sampled WAL was 18,560,632 bytes. RSS grew from 54,228 to 414,708 KiB with a sampled peak of 435,028 KiB. The growing corpus and retained timing samples confound leak detection. Repeat with fixed corpus and bounded histograms before claiming steady memory. This in-process run uses no HTTP timeout and one verified snapshot. No production load claim.
