# EdgarDB: Reproducible, Temporally Consistent Information Retrieval over Public Financial Disclosures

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
