# EdgarDB: Temporally Consistent Information Retrieval over Public Financial Disclosures

Working technical report. Automated evaluation only. No independent peer review.

## Abstract and problem

A financial search result can be textually relevant yet unavailable at the requested cutoff. We study how to retain the source of a value when downloads change, and how to evaluate ranked search without conflating row lookup with broad financial relevance. The contributions are engineering integrations. No new ranking algorithm is claimed.

## Related work

[BEIR](https://arxiv.org/abs/2104.08663) motivates evaluating across domains. We use its FiQA judgments separately from SEC row labels. [Malkov and Yashunin](https://arxiv.org/abs/1603.09320) describe HNSW. The optional FAISS implementation uses exact cosine as the approximation reference. Neither reference establishes accuracy on this corpus.

## Architecture and temporal model

[SQLite WAL and FTS5](../ARCHITECTURE.md) remain the local store. Each successful Company Facts refresh archives the previous and replacement observations in the same write transaction. The application appends previously unseen values. External SQL writers can still modify the database. Identical fiscal context and concept plus changed values are evidence for investigation. A change alone cannot establish a formal restatement. Unknown filing form yields a null amendment indicator. Filing date is day-granular. Same-day ordering is deterministic but has no intraday meaning. A recorded first_seen timestamp describes local archival time, including legacy backfill. It cannot establish when a value was publicly knowable. Use a verified immutable backup for vintage-specific analysis.

## Retrieval and benchmark design

[EdgarBench pilot](pilot.json) freezes six normalized primary rows from five accessions. Each manifest entry has a source URL, accession and SHA-256. Zero-based relevant and ranking arrays reference manifest order. Five agent-written questions have binary weak labels. Development, validation and test issuers are disjoint. A second author must adjudicate ambiguous labels and check paraphrase clusters before expansion. No parameter tuning was performed. Code and original question text follow the repository license. Issuer material retains its original attribution and rights.

## Results, ablation and failure analysis

On these six rows, macro nDCG@10 over all five questions is 0 for conjunctive lexical search and 1 for disjunctive BM25. The strict queries contain words absent from the rows. Matching on a few accounting terms makes the tiny ranked task easy. Two test questions cannot support a reliable population interval. The result tests the scoring harness only. Per-query reciprocal rank, nDCG@5/10 and recall@10/100 are provided. This pilot lacks realistic distractors and independent judgments.

The event manifest counts 950 distinct primary accessions and 612,412 passages. The [historical RC2 experiments](../BENCHMARKS.md) include a separate conditional FiQA bootstrap and a negative full-corpus feature-hash result. Those timings and model runs were not repeated for this pilot. Do not pool their estimates with the row experiment.

## Reproducibility and future work

From the repository root run `PYTHONPATH=. python benchmarks/edgarbench.py > /tmp/pilot.json`, then `diff research/pilot.json /tmp/pilot.json`. The harness checks row digests and corpus totals. Use the [existing passage evaluator](../benchmarks/evaluate_sec_qrels.py) with independently graded passages from a frozen snapshot for the next phase. Expand toward 500 questions covering events, risk, MD&A, amendments and historical comparisons. Freeze issuer families and paraphrase clusters before evaluation. Compare alternative engines only with identical eligible corpora and query budgets.

## Sustained workload

The [30-minute RC2 baseline](soak.json) completed 782,498 mixed reads with 100 readers, two active slots and 11,475 concurrent write batches. Integrity checks passed with zero recorded errors. The growing corpus and unbounded timing sample list confound RSS measurements. See [reproduction instructions](../BENCHMARKS.md#follow-up-30-minute-run). This run predates the history extension.

## Expanded experiments

The preceding six-row pilot and 30-minute results describe earlier snapshots. The experiments below extend coverage to the complete FiQA corpus. [Replication instructions](REPRODUCE.md) and [automated audit](AUDIT.md) document the evidence boundaries.

### Query semantics and provenance

A question about a period ending at E can have different answers at filing cutoff F and database observation time O. For a source version v with independently supported dissemination time P(v), a strict eligibility predicate is

`eligible(v, t, o) = known(P(v)) AND P(v) <= t AND observed(v) <= o`.

The local evidence function selects the most recently observed eligible version for one accession. The day-level statement projection uses filed <= F, end <= filed and valid duration rules. It cannot estimate intraday public availability. In particular, a later correction to a historical fact may share its filing date. Use a frozen database vintage to constrain such analyses.

```text
submissions -> identity check -> source digest -> transactional save
                                      |                 |
                               decoded cache     passages -> FTS5
Company Facts -> context validation -> archive -> current observations
                                                       |
                             snapshot <- SQLite WAL -> financial projection
```

### Execution and complexity

Tokenize at most 32 query terms for the FiQA experiment. Disjunctive FTS5 computes BM25 over matching postings. For dense search normalize query and passage embeddings, then scan N vectors of dimension d in O(Nd) similarity work or traverse a prebuilt HNSW graph. Approximate search cost depends on graph and search parameters. Bounded fusion scores each candidate by w/(60+r_lexical) + (1-w)/(60+r_dense), assigning absent channels zero. The candidate union has at most twice the pool size. Each source is ranked independently.

### Complete FiQA evaluation

57,638 documents, 80 train topics for fusion selection, 500 validation and 648 test. Lexical weight 0.25. The public test topics have prior experimental exposure. No test parameter selection was performed here. Report macro averages. nDCG divides discounted gain by its ideal value, using gain 2^grade minus one and denominator log2(rank+1). Reciprocal rank is truncated at ten. Unjudged items have zero gain.

| Method | nDCG@10 | MRR@10 | P@10 | R@10 | R@100 |
|---|---:|---:|---:|---:|---:|
| EdgarDB ranked | .234585 | .292013 | .064969 | .294660 | .517105 |
| Tantivy | .236649 | .296632 | .065741 | .297939 | .510774 |
| MiniLM exact | .360572 | .437996 | .100463 | .423317 | .677938 |
| MiniLM HNSW | .356965 | .434899 | .100000 | .418688 | .672410 |
| RRF | .367589 | .442139 | .105093 | .443885 | .672410 |

Paired bootstrap with 10,000 resamples of 648 test topics and seed 7102 gives a fusion-minus-ranked mean nDCG@10 delta of .133003 (95% percentile interval .111094 to .155426). Tantivy minus ranked is .002063 (interval -.002664 to .006902). The latter comparison does not resolve a relevance difference. These intervals quantify topic sampling only. HNSW loses .003607 nDCG@10 relative to exact search, with .995833 exact top-ten overlap. Its p95 was 10.454 ms versus 157.916 ms exact. Fusion p95 was 290.669 ms, constructed from channel runtimes plus fusion. The graph and embedding artifact used 223,024,340 bytes. Build throughput was 57.236 passages/s. See [metrics](full/metrics.json), [paired results](full/bootstrap.json) and [Tantivy](full/tantivy.json).

### Genuine SEC retrieval and ablation

For 17,827 XOM passages, both engines indexed the same combined section/body string and retained body text. SQLite used unicode61 with diacritic removal. Tantivy used its default text analyzer. Ten OR queries, one warm-up pass and twenty alternating measured passes per engine retrieved up to 100 IDs. SQLite built in .053 s and Tantivy in .141 s. Warm p95 was 1.331 ms versus .561 ms respectively. SQLite used 3,518,464 bytes and Tantivy 1,991,243. Removing stored body text in Tantivy reduced its footprint to 971,685 bytes. This separate trial has different storage semantics. The result warrants further trials with metadata filtering and simultaneous updates. Native extension development is deferred until end-to-end profiling justifies its consistency and recovery cost.

### Memory and saturation

Seven fresh processes varied connection count, cache budget, retention, corpus growth and query mode. At 100 connections after 800 lexical reads, RSS was 107,896 KiB at a 2,048 KiB cache target per connection and 59,932 KiB at 128 KiB. One connection used 37,120 KiB. At ten connections, retaining tuples raised traced heap by 96,127 bytes relative to the fixed baseline over 800 samples. Release did not immediately return all RSS to the OS. These ablations explain contributors, without assigning all historical growth to one source.

An open-loop stress test scheduled 600 requests/s, exceeding sustainable capacity. With 500 outstanding slots, 4,011 of 4,800 arrivals were dropped. Queue p95 for served requests reached 12.738 seconds. Two active database workers and mix skew under rejection limit comparisons across caps. The zero execution error count excludes rejected demand. See [open-loop evidence](scheduled.jsonl) and [memory traces](memory.jsonl).

## Corpus verification and recovery

The cumulative import observed 60 registrants, 5,230 filings including 90 amendments, and 3,294,557 normalized passages. The observed date range was January 2020 through December 2025. There were 3,897 unamended 8-Ks, so the corpus overrepresents current reports. The [final summary](final-summary.json) was recovered from command outputs. Raw events are available through [40 issuers](expanded.json). The final batch needs independent replication. Counts matched all 5,230 event identities and 3,358 cache objects matched their decoded hashes before the workspace disconnected. Only 37,083 of 130,944 financial observations have matching local primary accessions. Six selected statement lines matched. Formal amendment lineage and complete intraday availability remain open.

A private copy of a 20-issuer snapshot restored in 7.251 s with WAL enabled after audit. An initial disk exhaustion prevented publication as intended. A two-hour open-loop experiment was interrupted before the final write. The follow-up harness now publishes minute counters atomically to an optional operator-provided directory. A full rerun is pending. The completed 30-minute trial remains the endurance baseline.

## Reproduction and review

See [replication notes](REPRODUCE.md), [candidate manifest](candidate-manifest.json), [review gates](AUDIT.md) and [raw lexical trial](lexical.json). The 24 unjudged candidates span 12 questions. Candidate selection uses keyword and section filters, which bias coverage. No agreement score is available. Replicate with blind reviewers and additional retrieval pools before comparing systems on SEC relevance.

### Comparative measurements

```mermaid
xychart-beta
    title "FiQA test nDCG at 10 (648 topics)"
    x-axis ["FTS5", "Tantivy", "Exact", "HNSW", "Fusion"]
    y-axis "nDCG" 0 --> 0.4
    bar [0.234585, 0.236649, 0.360572, 0.356965, 0.367589]
```

```mermaid
xychart-beta
    title "Warm RSS after 800 synthetic lexical reads"
    x-axis ["1 connection", "10 connections", "100 connections", "100 with 128 KiB caches"]
    y-axis "MiB" 0 --> 110
    bar [36.25, 43.13, 105.37, 58.53]
```
