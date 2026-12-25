FROM ghcr.io/astral-sh/uv:0.13.15 AS uv
FROM python:3.12-slim-bookworm AS build
WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --all-extras --no-dev --no-install-project
COPY src src
RUN uv sync --locked --all-extras --no-dev --no-editable

FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 HOME=/app/artifacts OMP_NUM_THREADS=2
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/* \
 && mkdir -p artifacts web/public data && chown -R 10001:10001 artifacts web data
COPY --from=build /app/.venv .venv
COPY fixtures fixtures
COPY runbooks runbooks
RUN groupadd --gid 10001 incidentq && useradd --uid 10001 --gid 10001 --home-dir /app/artifacts --no-create-home --no-log-init incidentq
USER 10001:10001
EXPOSE 8061
HEALTHCHECK --start-period=90s --interval=15s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8061/readyz',timeout=3)"
CMD ["sh","-ec","python -m incidentiq.seed && exec uvicorn incidentiq.api.app:app --host 0.0.0.0 --port 8061 --timeout-graceful-shutdown 30"]
