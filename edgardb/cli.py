import argparse
import asyncio
from contextlib import closing
import json
from wsgiref.simple_server import make_server

from .api import application, dispatch, validate
from .sec import demo, ingest
from .store import connect, ALLOWED, audit_index


def main(argv=None):
    parser = argparse.ArgumentParser(prog="edgardb")
    commands = parser.add_subparsers(dest="cmd", required=True)
    for name in ["demo", "migrate", "status", "audit-index"]:
        commands.add_parser(name)
    serve = commands.add_parser("serve")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--host", default="127.0.0.1")
    sync = commands.add_parser("ingest")
    sync.add_argument("tickers", nargs="+")
    sync.add_argument("--form", action="append", choices=sorted(ALLOWED))
    sync.add_argument("--refresh", action="store_true")
    sync.add_argument("--max-filings", type=int, help="Bound new primary document attempts per invocation")
    find = commands.add_parser("search")
    find.add_argument("q")
    for k in ["ticker", "form", "company", "section", "mode", "weight", "limit", "offset"]:
        find.add_argument("--"+k)
    for cmd in [sync, find]:
        cmd.add_argument("--start")
        cmd.add_argument("--end")
    fin = commands.add_parser("financials")
    fin.add_argument("ticker")
    for k in ["period", "years", "as_of", "currency", "format"]:
        fin.add_argument("--"+k.replace("_", "-"))
    diff = commands.add_parser("compare")
    for k in ["ticker", "first", "second"]:
        diff.add_argument(k)
    diff.add_argument("--form")
    opts = {k:v for k, v in vars(parser.parse_args(argv)).items() if v is not None}
    cmd = opts.pop("cmd")
    try:
        with closing(connect()) as db:
            if cmd == "audit-index":
                report = audit_index(db)
                print(json.dumps(report, indent=2))
                if not report["ok"]:
                    raise SystemExit(1)
                return
            if cmd == "demo":
                demo(db)
            if cmd == "serve":
                with make_server(opts["host"], opts["port"], application) as http:
                    http.serve_forever()
                return
            if cmd == "ingest":
                validate({k:v for k, v in opts.items() if k in ("start", "end")}, "start end")
                symbols = [t for item in opts.pop("tickers") for t in item.split(",")]
                asyncio.run(ingest(db, symbols, forms=opts.pop("form", ALLOWED), **opts))
                opts.clear()
            path = {"compare":"/compare", "search":"/search"}.get(cmd, "/health")
            if cmd == "financials":
                path = "/companies/"+opts.pop("ticker")+"/financials"
            result = dispatch(db, path, opts)
            print(result if isinstance(result, str) else json.dumps(result, indent=2))
    except (OSError, ValueError, RuntimeError, LookupError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
