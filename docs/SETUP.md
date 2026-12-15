# Environment and dependency guide

[README](../README.md) · [Technical specification](../TECH_SPEC.md) · [Agent instructions](../AGENTS.md)

## Install once

Use a 64-bit Python 3.12.x environment. The repository pins the minor version in `.python-version` and constrains it in [pyproject.toml](../pyproject.toml). uv manages Python and the local virtual environment. The lockfile was created with uv 0.13.15. The CPU profile is the default for Windows x64 and Linux x64.

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/). On Windows use `winget install --id astral-sh.uv -e`. If Python is already installed, `python -m pip install uv==0.13.15` is an alternative. Reopen your terminal and check `uv --version`.
2. Extract the repository and open the directory with `pyproject.toml` as the VS Code workspace. Run `uv python install 3.12`.
3. Choose one row below. Each sync describes the complete set of extras to keep. uv can remove extras omitted from a later sync. Use `uv run --no-sync` for commands after installation.
4. In VS Code, select **Python: Select Interpreter** and choose `.venv/Scripts/python.exe` on Windows or `.venv/bin/python` on Linux/macOS. No PowerShell activation script is needed.

| Stage | Command |
|---|---|
| Documentation and lightweight checks | `uv sync --locked` |
| Image processing and model training | `uv sync --locked --extra vision` |
| Inference API and SQL | `uv sync --locked --extra vision --extra api` |
| Monitoring and detection | `uv sync --locked --extra vision --extra api --extra ops` |
| Complete Python stack | `uv sync --locked --all-extras` |

Run `uv run --no-sync python -m incidentiq.check base`, `vision` or `all` to match the installation. Use `vision` for intermediate profiles. The full check imports client libraries without starting a database, downloading pretrained weights or calling an LLM.

## What gets installed

The [manifest](../pyproject.toml) lists every direct Python dependency and the [lockfile](../uv.lock) records the resolution. Install through the profiles above.

| Profile | Packages | Why they are here |
|---|---|---|
| Base | pydantic, pydantic-settings | Validate typed records and configuration |
| Vision | torch 2.10.0, torchvision 0.25.0 | ResNet-18, transfer learning and telemetry autoencoder |
| Vision | Pillow, scikit-image, NumPy | RGB crops, blur simulation, sharpness and HOG features |
| Vision | pandas, scikit-learn, Matplotlib | Data audits, grouped splits, baselines, calibration and plots |
| API | FastAPI, uvicorn[standard] | Serve inspection and incident endpoints |
| API | SQLAlchemy, psycopg[binary], Alembic | PostgreSQL access and migrations |
| Agent | langgraph, langgraph-checkpoint-postgres | Stateful investigation and checkpoint recovery |
| Agent | langchain-openai, openai, mcp, pgvector | Model adapter, SDK, typed tools and vector search client |
| Ops | opentelemetry-api, opentelemetry-sdk, opentelemetry-exporter-otlp-proto-http, opentelemetry-instrumentation-fastapi | Trace requests and export telemetry |
| Ops | prometheus-client, langfuse | Metrics and model-call tracing |
| Dev, included by default | pytest, pytest-asyncio, httpx, Ruff, mypy | Tests, HTTP fixtures, lint, formatting and static types |

Pillow and scikit-image cover the initial crop, blur and feature pipeline. Add OpenCV only when a measured requirement warrants it. The MCP SDK is constrained to the 1.x API. A major upgrade requires rerunning client/server contract tests.

## Data and credentials

Download [ElectroCom61 v2](https://data.mendeley.com/datasets/6scy6h8sjz/2). Preserve the archive's original files under `data/raw/electrocom61-v2/`. Keep generated manifests and splits under `data/processed/` and model weights, plots and metrics under `artifacts/`. These local outputs are ignored by Git. Track dataset provenance and checksums in the experiment report.

The setup check uses random weights. A later training run using pretrained ResNet-18 will need a one-time weight download and a recorded checksum. CPU is enough for checks. For acceleration, choose a compatible build from the [PyTorch selector](https://pytorch.org/get-started/locally/) and test a separate training environment. The committed Linux and Windows indexes intentionally select CPU wheels.

No environment file is needed for these checks. When implementing services, copy `.env.example` to `.env` using `Copy-Item .env.example .env` in PowerShell or `cp .env.example .env` in Bash. These are proposed configuration names. Keep secrets on the server. Require explicit live mode and a positive cost limit for paid calls.

## Install later

| Milestone | External software | Purpose |
|---|---|---|
| 3 | Node.js 24 LTS, npm, React and TypeScript via Vite | Web client |
| 3 | Docker Desktop with Compose, PostgreSQL | Local database and service containers |
| 4 | OpenTelemetry Collector, Prometheus, Grafana | Telemetry collection and service dashboards |
| 5 | PostgreSQL pgvector extension and Langfuse or equivalent | Retrieval and model-call inspection |
| 7 | kind and kubectl | Local Kubernetes smoke test |

Python client packages do not install the corresponding servers. Version and pin service images when creating Compose files. The starter contains no web client or container deployment yet. Once milestone 3 starts, scaffold the client once from the project root if `web/` does not exist.

```bash
npm create vite@latest web -- --template react-ts
cd web
npm install
npm run dev
```

Commit `web/package-lock.json` with the web code. Subsequent clean installs use `npm ci` inside `web/`.

## Troubleshooting

- **Module missing.** Confirm the selected interpreter and sync the required profiles together. Use `uv run --no-sync python -c "import sys; print(sys.executable)"`.
- **Torch import or operator error.** Recreate the environment with `uv sync --locked --all-extras --reinstall-package torch --reinstall-package torchvision`. Avoid mixing CPU and CUDA wheels.
- **Lock mismatch.** Run `uv lock --check`. If the manifest was intentionally edited, run `uv lock`, inspect the diff and rerun the checks. Otherwise restore the matching files.
- **Windows script execution restrictions.** Use the uv commands directly. No policy change is necessary.

## References

[uv locking and syncing](https://docs.astral.sh/uv/concepts/projects/sync/) · [PyTorch index selection](https://docs.astral.sh/uv/guides/integration/pytorch/) · [Torch compatibility matrix](https://github.com/pytorch/pytorch/wiki/PyTorch-Versions) · [LangGraph](https://docs.langchain.com/oss/python/langgraph/install) · [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) · [Vite](https://vite.dev/guide/) · [AGENTS.md](https://developers.openai.com/codex/guides/agents-md/)
