FROM python:3.12-slim AS builder
WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY edgardb edgardb
RUN pip wheel --no-cache-dir --wheel-dir=/wheels ".[semantic,server]"

FROM python:3.12-slim
RUN useradd --system --create-home researcher && mkdir /data && chown researcher /data
COPY --from=builder /wheels /wheels
RUN pip install --no-index --find-links=/wheels "edgardb[semantic,server]" && rm -rf /wheels
USER researcher
WORKDIR /data
ENV EDGAR_DB=/data/edgar.db OPENBLAS_NUM_THREADS=1
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "from urllib.request import urlopen;urlopen('http://localhost:8000/api/v1/health',timeout=4)"
CMD ["sh","-c","edgardb migrate && exec uvicorn edgardb.server:app --host 0.0.0.0 --port 8000 --no-proxy-headers"]
