.PHONY: demo serve test check benchmark build
demo:
	python3 -m edgardb.cli demo
serve:
	python3 -m edgardb.cli serve
test:
	python3 -m unittest discover -s tests
	npm test
check:
	ruff check edgardb tests benchmarks
	npm run build
	git diff --exit-code -- edgardb/static/app.js
	python3 tests/measure.py
benchmark:
	python3 benchmarks/run.py
build:
	npm run build
	python3 -m build
