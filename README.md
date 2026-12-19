# IncidentQ
## Why did the inspection queue spike?

A factory inspection station sends a photo of each electronic component to a classifier. Suddenly, more items need manual review. The camera could be out of focus, the model server could be timing out, or an update could have changed the decision threshold. Each fault produces a similar queue and calls for a different response.

IncidentQ simulates that problem locally. **PyTorch identifies the component. LangGraph investigates the service.** A local operator can approve or decline a proposed change. The controller checks three fresh windows and rolls back failed changes.

[Technical specification](TECH_SPEC.md) · [Benchmark design](TECH_SPEC.md#evaluation) · [Build milestones](TECH_SPEC.md#delivery-plan)

> **Milestone 6 complete.** [Review a sandbox proposal](#reproduce-milestone-6). In separate trials with rules diagnoses and simulated approval, 30/30 treated shifts recovered and 0/30 untreated controls met the same criteria. No changes were made on 10 healthy shifts. See [recovery results](docs/RECOVERY.md), [investigation comparison](docs/INVESTIGATION.md) and [detector scorecard](docs/DETECTION.md).
>
> [Decision brief](docs/DECISION.md) · [Dataset audit](docs/DATA_AUDIT.md) · [Five-class model card](docs/MODEL_CARD.md) · [Demo notes](docs/REPLAY.md)

## Quick start

Use **64-bit CPython 3.12** and **uv**. Start with the vision profile. It includes the development tools, a matched CPU build of PyTorch and torchvision on Windows/Linux, and the image and ML libraries. No API key, image download, GPU or Docker installation is needed for the checks.

On Windows, install [uv](https://docs.astral.sh/uv/getting-started/installation/) once from PowerShell if missing.

```powershell
winget install --id astral-sh.uv -e
```

Reopen the terminal and open the folder containing `pyproject.toml` in VS Code. Run these commands there. If you installed uv through pip and your shell cannot find `uv`, use `python -m uv` in its place.

```bash
uv python install 3.12
uv sync --locked --extra vision
uv run --no-sync python -m incidentiq.check vision
uv run --no-sync pytest -q
```

Look for **CPU forward pass OK**. This checks a randomly initialised ResNet-18 on a dummy tensor. Select the interpreter inside `.venv` in VS Code. Keep that folder out of Git.

When you start the service and agent work, install all profiles together.

```bash
uv sync --locked --all-extras
uv run --no-sync python -m incidentiq.check all
```

[Setup and library guide](docs/SETUP.md) · [Python dependencies](pyproject.toml) · [Coding agent instructions](AGENTS.md)

## Repository guide

| Path | Purpose |
|---|---|
| [TECH_SPEC.md](TECH_SPEC.md) | Product scope, data contracts, experiments and acceptance criteria |
| [docs/SETUP.md](docs/SETUP.md) | Install profiles, platform notes, external services and troubleshooting |
| [src/incidentiq/check.py](src/incidentiq/check.py) | Offline environment and tensor checks |
| [tests/test_setup.py](tests/test_setup.py) | Tests for profile names, Python version and local Markdown links |
| [uv.lock](uv.lock) | Resolved dependencies for all Python profiles |

## Reproduce milestone 1

Use **Download All** on [ElectroCom61 v2](https://data.mendeley.com/datasets/6scy6h8sjz/2). Save the unopened archive as `data/raw/electrocom61-v2/source.zip`. With the vision profile installed, run the audit and inspect `data/processed/electrocom61-v2/pairs.jpg` before generating splits.

```bash
python -m uv run --no-sync python -m incidentiq.vision.manifest
python -m uv run --no-sync python -m incidentiq.vision.split
```

The output directory contains the audit, three CSV manifests, split counts and hashes, and `contact.jpg`. Keep these files local. For [milestone 2](TECH_SPEC.md#delivery-plan), use only rows with `pilot=1` from the training and validation manifests during development. Reserve the test manifest for final evaluation.

## Reproduce milestone 2

Use the vision environment and the manifests above. The following Windows PowerShell commands download the initial weights once, train the three models, then select the checkpoint and thresholds using validation data. Rerunning these steps replaces the local run files.

```powershell
New-Item -ItemType Directory -Force artifacts/vision | Out-Null
curl.exe -fsSL https://download.pytorch.org/models/resnet18-f37072fd.pth -o artifacts/vision/resnet18-f37072fd.pth
.venv/Scripts/python.exe -m incidentiq.vision.train
.venv/Scripts/python.exe -m incidentiq.vision.calibrate
```

After freezing the policy, run the held-out comparison once. Keep its results out of development decisions.

```powershell
.venv/Scripts/python.exe -m incidentiq.evaluation.vision
```

Find the checkpoints, training history, routing policy, test metrics and failure gallery in `artifacts/vision/`. These stay local. For milestone 3, load `Classifier.selected()` from `incidentiq.vision.predict` once and call `predict(image)` on each PIL component crop.

## Run the local shift demo

Use the milestone 1 manifests and milestone 2 checkpoints and policy. With PostgreSQL binaries and Node.js installed, run these commands from the repository root in Windows PowerShell. The database helper creates a separate loopback cluster under the ignored `artifacts/postgres/` directory.

```powershell
python -m uv sync --locked --all-extras --inexact
.venv/Scripts/python.exe -m incidentiq.storage.local start
.venv/Scripts/python.exe -m incidentiq.simulator.capture
.venv/Scripts/python.exe -m incidentiq.simulator.build
npm.cmd --prefix web ci
npm.cmd --prefix web run build
.venv/Scripts/python.exe -m uvicorn incidentiq.api.app:app --host 127.0.0.1 --port 8061
```

Open [SQL replay](http://127.0.0.1:8061/) or [offline replay](http://127.0.0.1:8061/replay). Choose **Image blur**, click **View evidence**, then compare **Threshold change**. Use the timeline to change the ten-second window. The offline page loads a local export without API calls to the database or model. See [demo notes](docs/REPLAY.md) for restart, shutdown and verification.

## Reproduce milestone 4

With the local database running and validation predictions cached, run the following from the repository root. This trains three detector seeds and writes the scorecard, curves, checkpoints, private schedules and window scores under `artifacts/detection/`. The [detector report](docs/DETECTION.md) explains the separate healthy fit and calibration shifts, the 100 held-out runs and the missed incidents.

```powershell
.venv/Scripts/python.exe -m incidentiq.evaluation.detection
```

Select **Timeout** in the demo and open the evidence to inspect a delayed request. The [Prometheus endpoint](http://127.0.0.1:8061/metrics) exposes replay summaries. No hosted monitoring service is needed.

## Reproduce milestone 5

Follow the [investigation setup](docs/INVESTIGATION.md#record-locally) for the first recording. With those local files, the database and web dependencies in place, run the following with the model server stopped. The dashboard displays saved evidence for a fixed cutoff, independent of timeline playback.

```powershell
.venv/Scripts/python.exe -m incidentiq.evaluation.investigation
.venv/Scripts/python.exe -m incidentiq.evaluation.investigation --test
.venv/Scripts/python.exe -m incidentiq.evaluation.challenges
.venv/Scripts/python.exe -m incidentiq.investigation.demo
npm.cmd --prefix web run build
```

## Reproduce milestone 6

With the milestone 5 recordings, PostgreSQL and all Python profiles installed, run these commands from the repository root. Restart the local API if it was already running.

```powershell
.venv/Scripts/python.exe -m incidentiq.policy.controller
.venv/Scripts/python.exe -m incidentiq.evaluation.recovery
npm.cmd --prefix web run build
.venv/Scripts/python.exe -m uvicorn incidentiq.api.app:app --host 127.0.0.1 --port 8061
```

The setup creates a local operator key at `artifacts/operator.key`. Keep it private. The [operator guide](docs/RECOVERY.md) explains how to review one proposal. The [offline replay](http://127.0.0.1:8061/replay) has no approval controls.

## One-minute walkthrough

| Time | What the reviewer does | What to look for |
|---|---|---|
| 0–10 s | Open a recorded shift | Baseline throughput, sample component crops and the manual review rate |
| 10–25 s | Choose **Image blur** and open **Investigation report** | Compare paired crops under **Image samples** |
| 25–40 s | Enter the operator key and select **Open review** | Inspect the proposed capture setting and five-minute expiry |
| 40–50 s | Choose **Approve and verify** or **Decline** | Compare three windows with the untreated control or inspect the escalation |
| 50–60 s | Open the **Threshold change** report | The graph escalated this case. The rules diagnosis in the comparison cannot override it. |

Viewing recorded reports requires no key. A decision closes the proposal for that shift. All changes stay in a disposable simulator.

## Two problems, two evaluations

1. **Can the model recognise the part?** Compare a classical image baseline with a fine-tuned ResNet-18. Report macro-F1, per-class recall and performance under blur. Low confidence routes an item to review.
2. **Can the agent explain an operational failure?** Compare fixed rules, a summary-only LLM, retrieval and a LangGraph agent on the same incidents. Count correct diagnoses, unsupported claims, unnecessary interventions, latency and cost.

A component photograph provides evidence about appearance. The image labels do not establish defects, downtime or root causes. Controlled simulator events provide separate incident labels.

## Architecture

```mermaid
flowchart TD
    A["Component images"] --> B["PyTorch inference"]
    B --> C["Review queue"]
    B --> D["Metrics, logs and traces"]
    C --> D
    D --> E["Alert and anomaly score"]
    E --> F["LangGraph investigation"]
    G["MCP evidence tools"] --> F
    H["Runbooks and prior cases"] --> F
    F --> I{"Enough evidence?"}
    I -->|No| J["Escalate with evidence gaps"]
    I -->|Yes| K["Propose a sandbox action"]
    K --> L["Operator approval"]
    L --> M["Verify recovery or escalate"]
```

## Required for version 1

- **Computer vision and deep learning.** Train a PyTorch classifier on RGB component crops. Compare it with a classical baseline. Train a small telemetry autoencoder separately and compare it with rules and Isolation Forest.
- **Investigation.** Build a stateful LangGraph workflow with read-only MCP tools, retrieval over runbooks and historical incidents, evidence validation and explicit abstention.
- **Operations.** Collect OpenTelemetry signals, track review volume and processing time in SQL, record model calls and enforce approval and recovery checks.
- **Delivery.** Ship a FastAPI service, React review screen, Docker Compose stack, automated tests, local Kubernetes smoke deployment and a recorded demo that runs without credentials.

## Data and first build

Use [ElectroCom61 v2](https://doi.org/10.17632/6scy6h8sjz.2) by Faiyaz and colleagues as the sole image dataset. Its 2,121 annotated images cover 61 component classes. Split the source images into training, validation and test groups before cropping individual components using the annotated bounding boxes. The classifier accepts one crop per request.

Start small. Create one clean batch and one blurred copy. Train the image baseline, record the scores, then demonstrate that a review spike can come from either blur or a threshold change. Only add the agent once a human can tell the cases apart from the evidence.

## What to publish

A reviewer should be able to inspect a successful diagnosis, a wrong diagnosis and an abstention. Include the dataset audit, model card, reproducible test configuration, cost comparison, two-minute walkthrough and a one-page engineering handover. Include a link to ElectroCom61 v2 and document the crop preparation steps.

See the [implementation plan](TECH_SPEC.md#delivery-plan) for acceptance tests and the order of work.
