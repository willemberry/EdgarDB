#!/bin/sh
# Local macOS quick start, using only the Python standard library.
set -eu
cd "$(dirname "$0")"
python3 -c 'import sys; assert sys.version_info >= (3,10), "Use Python 3.10 or later"'
python3 -m edgardb.cli demo
echo 'Open http://127.0.0.1:8000 in your browser. Press Control-C to stop.'
exec python3 -m edgardb.cli serve
