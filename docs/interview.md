# Ten interview questions

1. What happens if ingestion crashes after inserting half a filing? Trace the transaction, FTS triggers and retry path.
2. Why use CIK for the issuer and accession for a disclosure? Explain share classes and amendments.
3. How does the system prevent a 2025 restatement from leaking into a 2024 backtest? What can still go wrong within one day?
4. How would you derive Q4 operating cash flow from annual and nine-month values? Why is the same subtraction unreliable for EPS?
5. How does the index score a rare disclosure phrase, and how would ranking change if the retrieval unit were a whole filing?
6. When will the local latent model fail on an unfamiliar query? Explain vocabulary, rank truncation and subset size.
7. Why fuse ranks instead of adding similarity scores? How would you validate the weights without overfitting eight queries?
8. How does section alignment handle paragraph insertions and reordered risk factors? Which changes could it miss?
9. Why do the published p95 figures say little about public service latency? Design a representative load test.
10. What would you change to support multiple ingest workers without exceeding the SEC request budget or duplicating work?
