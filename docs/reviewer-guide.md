# External reviewer and technical interview guide

This is a request for scrutiny, not a claim that an independent review occurred.

## Start with reproduction

1. Clone the release candidate branch and inspect the three stacked PRs plus the RC commits.
2. Create an isolated Python environment; install `.[dev,semantic,server,neural]` (neural optional), then run `python -m unittest discover -s tests`, `npm ci --ignore-scripts --no-audit`, `npm run build && npm test`, `python -m build`.
3. Run `edgardb demo`, `edgardb audit-index`, and trace a primary financial source through the Python client. Review [release candidate evidence](release-candidate.md) for benchmark commands and limitations.
4. Inspect the 448-topic untouched evaluation, all test evaluation and failed quality improvement; reproduce the frozen weights rather than selecting weights on test.

## Questions to defend without assistance

- **Transactions:** Draw the SQL transaction containing passage replacement and FTS/vector trigger effects. Inject a NOT NULL failure in the second row and explain why earlier rows and embeddings survive. Examine WAL read-snapshot lifetime and checkpoint pressure.
- **Index identity:** Why accession, CIK, ticker and passage ID are not interchangeable. Explain why identical body content with corrected metadata must update the filing but need not recompute embeddings.
- **Ranking:** Explain FTS5 BM25, strict AND vs ranked OR, how independent channels avoid lexical admission bias, why raw cosine and BM25 scores are not calibrated, RRF weights and bounded candidate recall. Explain why 97% BM25 still loses to pure BM25 on untouched topics.
- **Evaluation:** Reproduce dev sampling, freeze weights, explain previous exposure of 200 test topics, paired bootstrap and why confidence intervals spanning zero do not establish improvement. Describe FiQA domain mismatch and how to create independent SEC labels anchored to immutable passage identities.
- **Neural retrieval:** Explain token truncation, masked mean pooling and normalized inner product. Distinguish ANN approximation recall from relevance. Trace staged batch commits, exact filtered fallback, manifest binding, atomic rename and new-snapshot rebuild on refresh. Explain why checksum is not authenticity and why graph memory limits corpus scale.
- **Temporal correctness:** Explain filing publication date vs reporting period, amended accessions, Company Facts current-view limitations, cumulative quarter subtraction, missing fields and source provenance. Show how an earlier cutoff rejects a later filing. Never equate date-only filtering with full bitemporal history.
- **Reliability:** Run the 1/10/25/50/100 reader workload; explain falling QPS, concurrent writer and WAL metrics, why 8 seconds is not a soak test, and how to design process-kill, power-loss and 250-reader experiments.
- **Security:** No network model download at runtime, trusted local FAISS only, verify snapshot/model digests, keep actual SEC contact outside Git, honor a single shared request clock, no unbounded archive import.

## Independent review sign-off (leave unfilled)

- [ ] Reproduce package/CI, tests and core retrieval metrics independently.
- [ ] Inspect temporal and amendment semantics against multiple real issuer filings.
- [ ] Reproduce neural recall/latency on a licensed model and verify snapshot recovery.
- [ ] Run a longer mixed workload and investigate the throughput cliff.
- [ ] Record reviewer identity, date, tested commit and concrete findings.
- [ ] Resolve critical defects before approving stable release.

No sign-off has been recorded.

## RC2 review focus

Use [release readiness](release-readiness.md) for the evidence matrix and human review checklist, and [BENCHMARKS.md](../BENCHMARKS.md) for actual measurements. Be prepared to explain why FIFO admission improves high-concurrency throughput but adds queue latency, how SQLite read snapshots and backup differ from SEC filing-date cutoffs, why a checksum is not a signature, what HNSW approximation recall means, and why restricted FiQA relevance is not evidence of SEC-wide neural superiority.
