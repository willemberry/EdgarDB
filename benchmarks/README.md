# Reproduce the measurements

Run `python3 -m pip install ".[semantic]"` and `python3 benchmarks/run.py` from the project root. No network calls occur during measurement. The captured run used Darwin arm64, Apple M2, 16 GB RAM, Python 3.12.16, NumPy 2.3.5 and SQLite 3.55.0. See [results.json](results.json).

Each of 400 generated HTML documents contains an item heading and 48 short paragraphs. A deterministic modulo rule varies which paragraphs contain the supply chain phrase. Total input was 2,715,150 ASCII bytes. Parsing and indexing are timed separately. Indexing includes digest calculation, SQL writes, FTS maintenance and one transaction per document on a temporary filesystem. The FTS size sums pages of the corpus shadow tables via SQLite dbstat. It excludes stored source passages and the write-ahead log.

After five warmups per operation the harness records 100 sequential wall-clock samples and reports nearest-rank percentiles. Lookup reads 49 rows by accession. Search requests 20 passages plus a count. The API measurement includes opening the database, a search, JSON encoding and decoding, and assertions. HTTP transport, SEC requests, parallel load and cold disk starts are excluded. The three distributions come from separate runs, so their percentiles need not be ordered.

| Retrieval on selected excerpts | Recall@5 | MRR@5 | nDCG@5 |
|---|---:|---:|---:|
| BM25 | 0.7857 | 0.8750 | 0.8586 |
| Latent semantic analysis | 0.8393 | 0.8750 | 0.8750 |
| Weighted reciprocal rank fusion | 0.9107 | 1.0000 | 0.9836 |

The eight query-to-ticker relevance sets are in run.py. The evaluation collapses repeated ticker hits, retains the first five distinct tickers and macro-averages binary relevance metrics. Reciprocal rank is zero for misses. nDCG divides discounted hits by the best possible ordering. The tiny excerpt set was selected by the project author. It favors terms used in the examples and includes only ten issuers. Do not generalize these numbers to the SEC archive.
