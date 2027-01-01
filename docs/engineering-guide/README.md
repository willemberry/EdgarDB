# EdgarDB engineering guide

Read alongside [the architecture](../../ARCHITECTURE.md), [schema](../schema.md), [decision records](../decisions.md) and [benchmarks](../../BENCHMARKS.md). Reproduce answers against the code before using them in an interview. Each section ends with a practical exercise.

## 1. Trace an issuer through sec.py

1. What identifies a registrant? Its SEC CIK. A ticker can change hands.
2. What identifies a filing? Its accession, including the original dashes in storage.
3. What does ticker lookup establish? The current directory association only.
4. How is historical XOM selected? The bounded historical experiment explicitly requests CIK 34088 and checks submissions identity.
5. Why use a shared client? Its lock coordinates request starts across tasks in that process.
6. How many simultaneous document tasks can a batch create? Four, still subject to the shared request clock.
7. Why can four requests overlap at three starts per second? Network service time can exceed the interval between starts.
8. What stops a denied run? AccessDenied propagates to the cohort harness and breaks the issuer loop.
9. Does checkpointing guarantee all history is present? No. Filters and bounded attempts restrict coverage.
10. Exercise — Diagnose an empty company. Check CIK, dates, eligible forms, accession skips and failure events in that order.

## 2. Storage and ingestion

11. Where is text normalized? store.py parses HTML into section and passage pairs.
12. Why skip hidden text? It can contain machine metadata outside visible disclosure text.
13. What is lost? Layout, some table structure and potentially useful hidden context.
14. Why hash normalized passages? To avoid rewriting unchanged content and invalidating vectors.
15. What does text_sha256 hash? UTF-8 re-encoding of the decoded source, before segmentation.
16. Can files with different bytes produce equal decoded text? Yes, decoding can replace invalid byte sequences.
17. What happens on an identical save? The existing passage IDs survive.
18. What if the reporting date alone changes? The metadata update path preserves unchanged passage vectors.
19. How is an old posting removed? A deletion trigger writes FTS5's delete command with old content.
20. Exercise — Force a NULL passage body. The constraint failure should roll back the replacement and preserve old hits.

## 3. Transactions and recovery

21. Why BEGIN IMMEDIATE? Acquire writer ownership before comparing and changing an accession.
22. How many writers commit concurrently? SQLite serializes writers.
23. How do readers coexist with a writer? WAL readers use a consistent end mark.
24. What holds back WAL reclamation? Outstanding readers needing older pages.
25. Why use a savepoint in a compound read? Nested reads can share the caller transaction.
26. Does RELEASE always commit caller writes? No, releasing an inner savepoint leaves the outer transaction intact.
27. Why use SQLite backup? It includes committed state when the main file alone may omit WAL changes.
28. What does a checksum detect? Byte changes relative to a trusted manifest.
29. What if both manifest and data are replaced? A matching digest alone cannot authenticate the publisher.
30. Exercise — Test a failed snapshot. Kill the builder during staging and verify no incomplete destination becomes readable.

## 4. Temporal financial data

31. What does period end mean? The economic date associated with a measurement.
32. What does filed mean? The source filing date used for day-level filtering.
33. What does accepted mean? An offset-aware submissions acceptance timestamp when supplied.
34. Can acceptance prove public dissemination? No. The stricter evidence lookup requires a separate supported publication time.
35. What is observed? The time a particular source version was recorded locally.
36. What does first_seen on imported legacy rows mean? First archival time here, potentially years after publication.
37. How are two time constraints combined? Both public and observed timestamps must satisfy their respective upper bounds.
38. How does the default SDK choose an issuer? It uses the current ticker mapping. Resolve historical identity separately.
39. What if the interval registry contains a gap? resolve raises LookupError.
40. Exercise — Test information leakage. Insert a later public correction, then query with earlier public and observation cutoffs independently.

## 5. Accounting and lineage

41. How do stocks and flows differ? Stocks have an instant context and flows span a reporting interval.
42. Why store decimal strings? They preserve decimal input for arithmetic before numeric serialization.
43. How does EPS differ from revenue? EPS uses currency per share.
44. How are annual durations screened? The selector accepts 330–380 inclusive days.
45. Which direct quarter durations qualify? 75–105 days.
46. When can cumulative amounts yield a quarter? Compatible consecutive periods share a start and concept within duration bounds.
47. Why avoid subtracting cumulative EPS? Weighted share counts can change.
48. Why return null for missing revenue? Zero would assert an observed amount.
49. Is a changed value a formal restatement? No. Examine concepts, scope, amendment form and issuer explanation.
50. Exercise — Trace free cash flow. Reconcile operating cash flow minus capex and inspect both source arrays.

## 6. Lexical retrieval

51. What does an inverted index store? Associations from terms to matching row IDs and positions.
52. What is the FTS5 content table? passage, keyed by its integer ID.
53. Why might a phrase be absent? Passage boundaries prevent a match spanning two rows.
54. How does ranked mode differ from lexical? Ranked admits disjunctive terms while lexical requires each token group.
55. Why does BM25 saturate? The frequency factor f(k+1)/(f+k(1-b+bL/avgL)) approaches k+1 as f grows.
56. What does b control? The strength of document length normalization.
57. Why order by ascending FTS5 rank? Better native BM25 matches have more negative scores.
58. Why can exact counts dominate? The engine may visit many matching postings even with a small result page.
59. Why can two BM25 implementations disagree? Tokenization, statistics, field weights and tie handling differ.
60. Exercise — Trace a poor result. Compare tokenization, term rarity, filters and matched section before adjusting any weights.

## 7. Vector retrieval

61. How long is a feature-hash vector? 256 float32 elements or 1,024 bytes.
62. Why signed hashing? Opposing signs reduce systematic collision bias.
63. Can unrelated terms match? Yes, hashing collisions can produce positive similarity.
64. Why normalize embeddings? Dot products of unit vectors equal cosine similarity.
65. What is the exact scan cost? O(Nd) distance work plus bounded top-k maintenance.
66. Why batch scans? Temporary matrix memory scales with batch size times dimension.
67. What determines neural index identity? Its source snapshot digest, model identity, dimension and coverage.
68. Why does HNSW use extra memory? It stores navigable neighbor links alongside the vectors.
69. Why exact fallback for restrictive filters? Filtering only approximate top hits can discard eligible neighbors.
70. Exercise — Compare two candidate pools. Measure rank overlap and relevance separately before choosing efSearch.

## 8. Evaluation

71. What is reciprocal rank? One divided by the first relevant rank, or zero on a miss.
72. What is Recall@K? Relevant items retrieved in K divided by all judged relevant items.
73. How is precision@10 different? Divide relevant hits by ten, even if fewer results are returned.
74. Why normalize DCG? Divide discounted gain by the ideal ordering for the same judgments.
75. What does RRF combine? Weighted reciprocal ranks with an offset, avoiding raw score calibration.
76. What is candidate recall? The share of relevant items available to the downstream ranker.
77. Why freeze a test split? Parameter selection against reported test scores gives optimistic estimates.
78. Why pair bootstrap samples? Both systems face the same resampled topics.
79. What is the FiQA subset bias? Only topics retaining a sampled relevant document enter evaluation.
80. Exercise — Challenge a perfect score. Inspect the six-row pilot for easy vocabulary matches and missing hard negatives.

## 9. Performance and fault diagnosis

81. Why can more readers reduce QPS? Contending execution, scheduling and per-connection cache work increase.
82. What does FIFO guarantee? Waiting permits are handed to queued clients in order, subject to cancellation.
83. Why can the queue dominate p95? Requests wait behind earlier service even when execution is quick.
84. What is coordinated omission? Slow completions suppress offered work in a closed-loop generator.
85. How does scheduled.py address it? It schedules independently of completion, measures from due time and counts rejections.
86. Are 500 outstanding slots 500 simultaneous SQL executions? No, the scheduled harness has two workers.
87. Why might RSS stay elevated after closing readers? Allocators may retain freed pages.
88. What does tracemalloc miss? Native allocations outside tracked Python allocators, including SQLite caches.
89. Why cap histogram size? Retained latency tuples grow with query count and distort memory analysis.
90. Exercise — Distinguish cache from leak. Repeat fresh processes with constant data, varying cache budgets, and compare warmed slopes.

## 10. Design review

91. Why keep SQLite after a faster Tantivy trial? It provides transactional postings with the financial data. A second index requires consistency and recovery protocols.
92. What would justify Rust? A profiled hot path with meaningful end-to-end gains and differential correctness tests.
93. Where would a PyO3 boundary belong? Around a batched operation to amortize language transitions. No such extension ships.
94. What makes offset pagination unstable? New commits can change rank positions between requests.
95. How would you freeze pagination? Bind requests to one immutable snapshot and a deterministic order.
96. What limits public deployment? No built-in authentication or global multi-process quotas.
97. Can a read-only agent still exhaust resources? Yes. Limit input, response size, concurrent work and client privileges.
98. How should one scale SEC workers? Use a shared rate coordinator or a single downloading process. Independent client clocks do not coordinate.
99. Design a trusted index distribution mechanism. Authenticate manifests, bind source and model digests, and verify before native loading.
100. Design a release rollback. Retain the previous package and verified pre-migration snapshot, isolate writers, restore to a separate path, verify invariants and switch only after review.
