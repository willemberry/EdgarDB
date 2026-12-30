# Try EdgarDB in one minute

From a checkout with Python 3.10+ and SQLite FTS5, use an empty demo database.

```sh
export EDGAR_DB="$PWD/demo.db"
python -m edgardb.cli demo
python -m edgardb.cli serve
```

1. Open [the local workspace](http://127.0.0.1:8000). The label identifies excerpts.
2. Click the supply chain example. Use J and K to select a passage. Open it and follow its SEC link.
3. Open Companies and select AAPL. Expand a revenue value to see its reporting period, publication date and accession.
4. Compare the two annual reports. The colored edits cover selected passages only.
5. Install the package in a notebook environment with `python -m pip install .` and run [the SDK notebook](../examples/research.ipynb) against that server. The built-in server is for loopback use only.

## Preflight for a hosted demo

Use a dedicated Docker project, separate from private data. Review the merged configuration before starting.

```sh
docker compose -p edgardemo -f docker-compose.yml -f compose.demo.yml config --quiet
docker compose -p edgardemo -f docker-compose.yml -f compose.demo.yml build
docker compose -p edgardemo -f docker-compose.yml -f compose.demo.yml run --rm app edgardb demo
docker compose -p edgardemo -f docker-compose.yml -f compose.demo.yml up -d
curl --fail http://127.0.0.1:8000/api/v1/health
```

Expect 11 sample filings and 13 passages. The overlay keeps the host port on loopback and limits CPU, memory, connections and processes. SQLite still needs its data volume for WAL files. A proxy in front of this instance shares one backend rate budget. Before exposing any route, configure TLS, per-client throttling, request size and time limits at the edge. Review access logs and test overload recovery. The service has no authentication. Do not serve private databases. This configuration has not been deployed publicly.

## Distribution checklist

Run `python -m build`, then `python -m twine check dist/*` in a fresh checkout with build and twine installed. Smoke-test the wheel outside the checkout and verify package ownership and version availability. Confirm the release tag, metadata, reviewed checksums and protected publisher configuration with the maintainer. Require explicit approval for any registry upload, deployment or announcement. Avoid publishing contact environment variables and caches.

## Draft launch material

**Show HN title** — Show HN: EdgarDB, a local SEC filing search engine with point-in-time financials

**First comment** — I wanted to see the filing behind a financial number and find out whether it was already public on a particular date. EdgarDB runs locally with SQLite FTS5. The offline demo has excerpts from 11 filings. I’d like feedback on how the reader handles conflicting observations and changes across annual reports.

**Python community** — I built a Python client for searching SEC filings and tracing reported figures to their source. The standard library runs the basic demo. There’s a notebook that walks through pagination, evidence links and a dated revenue query. I’d especially appreciate feedback on the API for missing values.

**Short article** — [Why a disclosure database needs two clocks](engineering.md). [Technical interview questions](interview.md).
