# Contributing

Create a virtual environment with Python 3.12, install `python -m pip install ".[dev,semantic,server]"` and run `npm install` with Node 22+. Run `make test`, `make check` and `make build`. After editing the TypeScript source, run `npm run build` and commit the generated JavaScript alongside it.

For Chromium tests run `npx playwright install chromium`, load the offline demo and start the API. Run `npm run e2e` in a second terminal. Use a fresh database. The frontend integration test uses its own temporary database. No test needs live SEC traffic.

Keep fixes small and include a regression test. For a new financial mapping provide a public accession, fiscal context, unit, expected output and a counterexample where it should not apply. For ranking work publish judgments, commands and raw results. Keep personal data and raw credentials out of issues and commits.
