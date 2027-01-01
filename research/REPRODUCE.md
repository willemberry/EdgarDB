# Replication notes

Use Python 3.12 on Linux, from repository root. Install the project with semantic extras. Install tantivy==0.27.0 separately for the lexical comparison. These experiments do not add a native runtime requirement to EdgarDB.

## Memory and scheduling

Each memory invocation must run in its own fresh process. Start with an empty output. The 100-reader warmup touches one request per reader. RSS per connection includes the workload and allocator cost. Python heap counts exclude native caches.

```sh
export OPENBLAS_NUM_THREADS=1 PYTHONPATH=.
for params in '' '--connections 1' '--connections 100' '--connections 100 --cache 128' '--grow' '--retain' '--mode vector'; do
    python benchmarks/memory.py $params >> /tmp/memory.jsonl
done
python benchmarks/scheduled.py --seconds 8 --rate 600
python benchmarks/scheduled.py --caps 100 --seconds 7200 --rate 30 --progress ./run-progress
```

The scheduled harness uses 10,000 synthetic passages plus demo, a rolling ten-passage replacement, maintenance every five writes, one verified backup and two database workers. Arrival times use a monotonic clock. At each due time, admit or count a rejection immediately. Rank, vector, fusion and financial requests rotate before admission. Saturation can skew the accepted mix. Completion timing includes queue delay from scheduled time, including scheduler stalls. Report admitted completions divided by wall duration through drain. Drops have no latency sample. Millisecond histograms round up and mark overflow above 30 seconds. Storage for samples is bounded by the configured maximum duration. This differs from the RC2 closed-loop test.

## Genuine data

Set SEC_USER_AGENT privately for one process and SEC_RPS=3. Use a dedicated writable directory. First run with --issuers XOM and the default 50-filing budget, then reuse the database and events with the full cohort and --per-issuer 100. An earlier version recorded the first 50 without decoded text digests. Never bypass a denial. Resume after resolving the cause with the same arguments. Raw databases stay local.

```sh
PYTHONPATH=. python benchmarks/live_multiissuer.py --execute --database /tmp/sec.db --events /tmp/events.jsonl --issuers XOM
PYTHONPATH=. python benchmarks/live_multiissuer.py --execute --database /tmp/sec.db --events /tmp/events.jsonl --per-issuer 100
PYTHONPATH=. python benchmarks/reconcile_live.py /tmp/sec.db
python benchmarks/compare_lexical.py /tmp/sec.db /tmp/events.jsonl
python benchmarks/candidates.py /tmp/sec.db > /tmp/pairs.json
python benchmarks/annotate.py /tmp/pairs.json /tmp/a.json --reviewer A
python benchmarks/annotate.py /tmp/pairs.json /tmp/b.json --reviewer B
python benchmarks/annotate.py /tmp/pairs.json /tmp/resolved.json --reviewer C --adjudicate /tmp/a.json /tmp/b.json
```

Grade blind to rankings. Review full source and relevant cutoff first. Grade relevance 0 for unrelated, 1 for context only, 2 for partial evidence and 3 for direct support. Distinct reviewer IDs are necessary but do not certify human independence. Unweighted Cohen kappa is undefined with unit expected agreement. Candidates are selected by section and keyword with at most two passages per topic. This pool has selection bias. Use independent retrieval pools and issuer-disjoint semantic duplicate review before ranking evaluation.

The first cohort run and resumed cohort have separate clock measurements. Use the XOM-only run first, then the full run as above. Regenerate candidate text locally with candidates.py. The committed candidate-manifest.json omits body text. Verify the normalized SHA-256 and accession before grading. A topic's two candidates share the same question_id.

## FiQA full evaluation

Follow the pinned artifacts and Linux isolation instructions in BENCHMARKS.md, with NumPy, ONNX Runtime 1.32.0, tokenizers 0.23.3 and faiss-cpu 1.16.1. Check the archive digest against full/metrics.json. The generic script retains its subset description even at full size. The full run used every document, all 500 validation topics and all 648 test topics. These public test topics were previously used for other experiments. No new weights were selected from their results.

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=. python benchmarks/offline_linux.py benchmarks/evaluate_neural.py /tmp/fiqa.zip --model /tmp/minilm --work /tmp/fullfiqa --size 57638 --raw /tmp/fullraw
PYTHONPATH=. python benchmarks/full_statistics.py /tmp/fiqa.zip research/full/topics.jsonl.gz
gzip -dc research/full/topics.jsonl.gz > /tmp/replay.jsonl
python benchmarks/bootstrap_neural.py /tmp/replay.jsonl
```

Bootstrap report wording was corrected for full coverage. Precision uses the exact relevant hit count implied by per-query recall and the qrel denominator. The primary lexical trial stores text in both engines. The secondary lexical-id-only trial omits stored body text in Tantivy only, so its storage is asymmetric. Remove stored=True on the text field to reproduce that ablation.

## Expanded corpus

Use SQLite backup to copy the first cohort to a separate file, then use the same controlled environment. Run one process at a time. Use a private, disk-budgeted EDGAR_SOURCE_CACHE outside Git. Resume by repeating the same command with its existing database and event path after any access restrictions clear. The first benchmark sequence exercised resume with 50 already committed XOM filings. Prefix commands with PYTHONPATH=. as shown above.

```sh
export PYTHONPATH=. SEC_RPS=3
python benchmarks/live_multiissuer.py --execute --per-issuer 100 --issuers IBM ORCL INTC AMD QCOM TXN CSCO CRM ADBE NFLX DIS NKE MCD SBUX HD LOW V MA C WFC --database /tmp/expanded.sqlite --events /tmp/expanded.events
# Back up expanded.sqlite to enddb.sqlite before the last stage.
python benchmarks/live_multiissuer.py --execute --per-issuer 75 --issuers T VZ TMUS CMCSA FDX DUK SO NEE COP SLB EOG BMY LLY MRK ABBV TMO ABT BA RTX LMT --database /tmp/enddb.sqlite --events research/final-events.jsonl
python benchmarks/reconcile_live.py /tmp/enddb.sqlite
python benchmarks/live_queries.py /tmp/enddb.sqlite
```

The first cohort ran during development, before acceptance recording was added. Later cohorts include acceptance and decoded hashes. Local first_seen cannot be backdated. Dates and the list of eligible submissions may change upstream. Compare the compressed event logs and digests before interpreting differences. Each summary includes cumulative database counts and per-invocation timings.

For the additional Tantivy baseline run `PYTHONPATH=. python benchmarks/fiqa_tantivy.py /tmp/fiqa.zip /tmp/tantivyraw`. Ensure the compressed neural topic artifact is present. The two-stage measurements use the same host and qrels at different times. The Tantivy timing covers parsing, search and stored ID retrieval. The EdgarDB BM25 path also computes counts, joins and response excerpts. Do not interpret the cross-run latency ratio as an isolated engine comparison. The XOM comparison uses a narrower common task. Use `python benchmarks/check_manifest.py /tmp/enddb.sqlite research/cohort-events.jsonl.gz research/expanded-events.jsonl.gz research/final-events.jsonl --cache /tmp/edgar-cache` on the completed database. Generate that final JSONL locally using the last stage above. Its original log was unavailable after a workspace outage. Keep generated logs outside version control. Missing local cache objects are counted separately from mismatches.

Use a new private directory on durable storage for --progress. The subsequent checkpoint patch records interim counters at scheduled one-minute boundaries. Checkpoints omit final integrity tests, are always marked incomplete and cannot certify an endurance result. Restart interrupted workload trials from a fresh fixture.
