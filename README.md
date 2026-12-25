# IncidentQ

IncidentQ detects when an AI inspection station starts sending too much work to human reviewers. It traces the spike to image quality, routing policy or inference delays and lets an operator test a fix in a simulator.

**[Try the offline demo](demo/index.html)** · [Dashboard setup](docs/deployment.md) · [Benchmark report](docs/benchmarks.md) · [Operator runbook](docs/runbook.md)

Download [index.html](demo/index.html) with GitHub's **Download raw file** button and open it in a browser. Choose **Image blur**, investigate the alert, then approve or reject a simulated fix. The file embeds recorded predictions and rules evidence. It works offline without credentials.

![Recorded walkthrough from a healthy station to a paired recovery check](docs/assets/preview.gif)

## Why monitor the review queue?

An inspection API can return successful responses while the line slows down. If the confidence cutoff rises, the same component images and model scores can suddenly generate extra manual work. A service uptime check will miss it.

In the blur recording, six of 20 requests go to review in the first affected window. The next window sends five more. The detector confirms a spike at 02:50. Comparing the paired images shows that 96 of the last 120 crops lost over 60% of their sharpness. Timing and cutoff stayed stable. The proposed action is to request fresh captures. An operator can compare three new windows against identical untreated traffic.

![SQL dashboard showing the peak review rate, alert marker and evidence controls](docs/assets/dashboard.png)

The React dashboard displays stored shifts and recorded LangGraph reports. Its authenticated backend persists operator decisions. The [guided demo](docs/demo.md) simulates those decisions in the browser. Live single-crop inference requires a separately built checkpoint.

## How it works

```mermaid
flowchart LR
  A[Validation crops] --> B[PyTorch classifier]
  B --> C[Cached predictions]
  C --> D[Shift simulator]
  D --> E[(PostgreSQL)]
  E --> F[Window alerts]
  F --> G[FastAPI]
  G --> H[React dashboard]
  G --> I[Prometheus and Grafana]
  G --> J[OpenTelemetry to Jaeger]
  G -->|Optional live crop| K[Inference worker]
```

```mermaid
flowchart LR
  A[Time-bounded snapshot] --> B[Rules]
  A --> C[Read-only MCP tools]
  D[Runbooks and prior cases] --> C
  C --> E[LangGraph investigation]
  B --> F[Evidence checks]
  E --> F
  F -->|Uncertain| G[Escalate]
  F -->|Supported action| H[Operator review]
  H -->|Approve| I[Paired simulator trial]
  H -->|Decline or expire| G
  I --> J[Verify or roll back]
```

PyTorch supplies calibrated component scores. PostgreSQL stores time-scoped observations, checkpoints and the decision log. FastAPI keeps approval outside model tools. LangGraph coordinates evidence collection, retrieval and an independent reviewer. PGlite with pgvector builds a small offline search index. React connects each finding to its source records. [Architecture and trust boundaries](docs/architecture.md)

## What the experiments show

| Evaluation | Measured result |
|---|---|
| ResNet-18 on 131 held-out crops | Macro F1 1.000 clean, 0.889 blurred |
| Detection across 100 simulated shifts | 73/75 faults, 0/25 false alarms, median delay 20 s |
| Diagnosis at 60 seconds after injection | Rules 74/75, fixed RAG 74/75, fixed summary 73/75, LangGraph 47/75 |
| Rules at first alert plus up to 20 seconds | 43/75 correct, 30 abstentions, 2 missed alerts |
| Independent recovery trials with rules and simulated approval | 30/30 faults recovered, 0/10 healthy interventions |

![Comparison of fixed-time accuracy and first-alert decisions](docs/assets/benchmark.png)

Rules matched fixed RAG at much lower latency. LangGraph confirmed only one of 25 threshold changes. The reviewer often disagreed with the investigator, so the gate escalated. The SQL dashboard preserves those escalations. For well-defined faults, start with rules and require a person to authorize intervention. The separate recovery experiment says nothing about LangGraph recovery success.

The [full report](docs/benchmarks.md) includes confusion matrices, timing, a development-only reviewer experiment and [machine-readable results](docs/benchmark.json). The first-alert gap makes time-aligned threshold replay the next priority.

## Quick start

**Standalone** — Open `demo/index.html` directly or run `python -m http.server 8070 --bind 127.0.0.1 --directory demo` and visit [the demo](http://127.0.0.1:8070/).

**Native application** — Use Python 3.12, uv, Node 24 and PostgreSQL binaries. From the repository root run the following commands.

```sh
uv sync --locked --all-extras
npm --prefix web ci
uv run --no-sync python -m incidentiq.storage.local start
uv run --no-sync python -m incidentiq.seed
npm --prefix web run build
uv run --no-sync uvicorn incidentiq.api.app:app --host 127.0.0.1 --port 8061
```

Visit [the dashboard](http://127.0.0.1:8061/) or [read-only replay](http://127.0.0.1:8061/replay). For a persisted sandbox decision see [operator access](docs/deployment.md#operator-access-and-inference).

**Tests and benchmarks** — With the native server running, open another terminal.

```sh
python scripts/smoke.py
uv run --no-sync pytest -q
npm --prefix web run lint
uv run --no-sync python -m incidentiq.evaluation.recovery
uv run --no-sync python -m incidentiq.evaluation.release
```

Set `INCIDENTIQ_TEST_DB=1` in the test environment for database coverage. See [browser tests](docs/demo.md), [training and reproduction](docs/reproduce.md) and [setup profiles](docs/SETUP.md).

**Deployment status** — All seven milestones have passed local validation. The same application smoke test passed on Windows, Docker Compose and a local kind cluster. With Docker running, stop the native server and run `docker compose up --build`. See [deployment and monitoring](docs/deployment.md) for the optional Grafana dashboard, Prometheus checks and Jaeger traces.

## Repository map

| Location | Purpose |
|---|---|
| `src/incidentiq/` | Vision, simulation, detection, investigation, policy, API and evaluation |
| `web/` and `demo/` | React operations dashboard and standalone HTML |
| `fixtures/` and `runbooks/` | Portable recordings and reviewed guidance |
| `tests/` and `web/tests/` | Python and browser checks |
| `infrastructure/`, `scripts/` and `.github/workflows/` | Local deployment, monitoring and automation |
| `docs/` | Experiments, [handover](docs/handover.md) and limitations |

## Scope and attribution

The pilot uses five classes, a small number of inferred source groups, reused validation images and simulated disturbances. Clean images produced no baseline reviews. Test on diverse traffic with normal review noise before considering real use. The sandbox has no factory connection.

Faiyaz, Osmani, Rahman and Deepti, [ElectroCom61 v2](https://doi.org/10.17632/6scy6h8sjz.2), Mendeley Data, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Examples were cropped, resized, JPEG encoded and sometimes blurred. See [data audit](docs/DATA_AUDIT.md), [model card](docs/MODEL_CARD.md) and [fixture provenance](fixtures/README.md).
