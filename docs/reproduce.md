# Rebuild the original experiments

Use a separate checkout for new training and recordings. The portable replay expects the original cache checksum. For a seeded installation see [deployment](deployment.md).

## Reproduce milestone 1

Use **Download All** on [ElectroCom61 v2](https://data.mendeley.com/datasets/6scy6h8sjz/2). Save the unopened archive as `data/raw/electrocom61-v2/source.zip`. With the vision profile installed, run the audit and inspect `data/processed/electrocom61-v2/pairs.jpg` before generating splits.

```bash
python -m uv run --no-sync python -m incidentiq.vision.manifest
python -m uv run --no-sync python -m incidentiq.vision.split
```

The output directory contains the audit, three CSV manifests, split counts and hashes, and `contact.jpg`. Keep these files local. For [milestone 2](../TECH_SPEC.md#delivery-plan), use only rows with `pilot=1` from the training and validation manifests during development. Reserve the test manifest for final evaluation.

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

Open [SQL replay](http://127.0.0.1:8061/) or [offline replay](http://127.0.0.1:8061/replay). Choose **Image blur**, click **View evidence**, then compare **Threshold change**. Use the timeline to change the ten-second window. The offline page loads a local export without API calls to the database or model. See [demo notes](REPLAY.md) for restart, shutdown and verification.

## Reproduce milestone 4

With the local database running and validation predictions cached, run the following from the repository root. This trains three detector seeds and writes the scorecard, curves, checkpoints, private schedules and window scores under `artifacts/detection/`. The [detector report](DETECTION.md) explains the separate healthy fit and calibration shifts, the 100 held-out runs and the missed incidents.

```powershell
.venv/Scripts/python.exe -m incidentiq.evaluation.detection
```

Select **Timeout** in the demo and open the evidence to inspect a delayed request. The [Prometheus endpoint](http://127.0.0.1:8061/metrics) exposes replay summaries. No hosted monitoring service is needed.

## Reproduce milestone 5

Follow the [investigation setup](INVESTIGATION.md#record-locally) for the first recording. With those local files, the database and web dependencies in place, run the following with the model server stopped. The dashboard displays saved evidence for a fixed cutoff, independent of timeline playback.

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

The setup creates a local operator key at `artifacts/operator.key`. Keep it private. The [operator guide](RECOVERY.md) explains how to review one proposal. The [offline replay](http://127.0.0.1:8061/replay) has no approval controls.
