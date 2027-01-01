# Contributing

Create a virtual environment with Python 3.12, install `python -m pip install ".[dev,semantic,server]"` and run `npm install` with Node 22+. Run `make test`, `make check` and `make build`. After editing the TypeScript source, run `npm run build` and commit the generated JavaScript alongside it.

For Chromium tests run `npx playwright install chromium`, load the offline demo and start the API. Run `npm run e2e` in a second terminal. Use a fresh database. The frontend integration test uses its own temporary database. No test needs live SEC traffic.

Keep fixes small and include a regression test. For a new financial mapping provide a public accession, fiscal context, unit, expected output and a counterexample where it should not apply. For ranking work publish judgments, commands and raw results. Keep personal data and raw credentials out of issues and commits.

For a reproducible frontend install use `npm ci --ignore-scripts --no-audit`. Run `python -m unittest discover -s tests`, `npm run build`, `npm test`, and regenerate the OpenAPI fixture when changing HTTP routes. Native neural tests may need the optional `neural` extra; normal tests must not download model files or use SEC traffic. Preserve raw benchmark artifacts and negative results. Live benchmarks require the explicit execute flag and authorized SEC contact environment variable, and must respect fair access. Never stage a database or private contact. See [release reviewer checklist](docs/release-readiness.md).
