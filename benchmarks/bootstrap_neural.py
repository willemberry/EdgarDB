"""Paired held-out topic bootstrap; descriptive, never used for model selection."""
import argparse
import json
import random
import statistics
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", nargs="+", type=Path)
    args = parser.parse_args()
    rows = [json.loads(line) for path in args.raw for line in path.read_text().splitlines() if line]
    test = [r for r in rows if r["split"] == "test"]
    if not test or len({r["qid"] for r in test}) != len(test):
        parser.error("Supply unique held-out topic records")
    result = dict(method="Post-hoc paired topic bootstrap of conditional FiQA held-out nDCG@10; percentile intervals, not tuning or SEC validation",
                  seed=7102, replicates=10000, topics=len(test), comparisons={})
    for method in ("exact", "hnsw", "fusion"):
        delta = [r["scores"][method]["ndcg10"] - r["scores"]["bm25"]["ndcg10"] for r in test]
        rng = random.Random(result["seed"])
        samples = sorted(sum(rng.choices(delta, k=len(delta))) / len(delta) for _ in range(result["replicates"]))
        result["comparisons"][method] = dict(mean_delta=round(statistics.mean(delta), 6),
            ci95=[round(samples[249], 6), round(samples[9749], 6)])
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
