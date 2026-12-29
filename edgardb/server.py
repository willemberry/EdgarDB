"""ASGI deployment adapter. Dispatch blocking SQLite reads in the worker pool."""
from fastapi import FastAPI, Request, Response

from .api import HEADERS, openapi, response

app = FastAPI(title="EdgarDB", redoc_url=None)
app.openapi = openapi


@app.get("/{path:path}", include_in_schema=False)
def route(path: str, request: Request) -> Response:
    status, mime, body = response("/"+path, request.url.query, request.client.host if request.client else "local")
    return Response(body, status_code=status, media_type=mime, headers=HEADERS)
