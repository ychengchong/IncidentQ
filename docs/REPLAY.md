# Shift replay operator guide

[Setup and start](reproduce.md#run-the-local-shift-demo) · [Model card](MODEL_CARD.md) · [Dataset audit](DATA_AUDIT.md)

## Inspect the spike

Switch between the four recordings for station 01. The cards cover a whole shift. Select a ten-second interval on the chart to change the rule explanation and inspection table. Toggle between new reviews as a fraction of traffic and the queue depth at the end of each interval. The queue processes one waiting item every five seconds when available. **Play** advances ten simulated seconds every 1.2 seconds.

Start at 02:30. Follow **View evidence** or select any inspection row to compare the reference with the observed crop, recorded timing, calibrated confidence, configuration version and routing threshold. The images are resized thumbnails. Sharpness was computed before thumbnailing. The static replay has no approval controls. The SQL dashboard allows [authenticated sandbox review](RECOVERY.md) when a recorded proposal is valid.

| Seed 61 recording | Reviewed | Peak ten-second rate | Peak end-of-window backlog | Diagnosis during the intervention |
|---|---:|---:|---:|---|
| Clean | 0/720 | 0% | 0 | Normal operation |
| Image blur | 32/720 | 30% | 14 | Image blur likely |
| Threshold change | 32/720 | 25% | 14 | Threshold increased |
| Timeout | 41/720 | 30% | 23 | Inference timeout |

These are matched development replays with repeated inputs. They do not measure held-out diagnosis accuracy. The selected five-class model used only 162 validation crops here. Its correct and incorrect predictions are indistinguishable to the replay.

## How the shifts work

- Capture warms up the selected model and records CPU predictions, elapsed milliseconds, thumbnails and variance of the grayscale Laplacian on clean and Gaussian-blurred images. The local cache groups records by model checksum, source hash and blur radius. Cache hits preserve the original timings.
- The simulator reuses a seeded permutation at two requests per second for six minutes. Seed 61 places a 90-second intervention at 150 seconds. The clean shift has a sham interval. The blur shift uses radius five on four of every five arrivals in the interval. The threshold shift raises the cutoff from 53.29% to 99.09% using the clean validation score distribution. It restores the earlier value on schedule. This is a simulation event, never evidence of successful remediation.
- A simulated timeout records 150 ms against a 100 ms deadline, routes to review and leaves the class and score empty. The latency card covers successful requests only. The [alert rule](DETECTION.md) waits for two consecutive eligible windows. The explanation describes the selected window even before an alert.
- The diagnosis uses observed measurements and available baseline windows in the first two minutes. It compares median timing with 1.5 times baseline, paired sharpness ratios with 0.4 and 0.8, and current review counts with the old cutoff on identical scores. A timeout requires a matching delay, trace and review route. Missing evidence or low traffic can cause abstention. Private event schedules stay in `data/processed/replay/`.
- PostgreSQL views `visible_inspections`, `window_stats` and `daily_stats` scope records to each shift's half-open UTC interval. A trace ID uniquely identifies one request. Successful timings alone enter latency percentiles. Error rate counts service failures. Review volume cannot establish classification accuracy.
- The builder writes content-addressed JSONL records locally and a generated `web/public/replay.json` containing observations, predictions, rule results and attributed thumbnails. Rebuilding with unchanged records leaves SQL counts unchanged. Conflicting records are rejected. Use a fresh seed with `incidentiq.simulator.build --seed 62` and select `/?batch=R62` for a different run. Rebuild the frontend to update its static copy.

## Local operation

With the generated files already installed, start the database and run Uvicorn from the repository root. Stop foreground Uvicorn with Ctrl+C, then run `.venv/Scripts/python.exe -m incidentiq.storage.local stop`. The cluster uses 127.0.0.1 port 55461 and an automatically generated local password. Keep the entire artifacts directory private.

FastAPI serves the SQL dashboard at `/` and the static dashboard at `/replay`. A static host can serve the built directory at its root with `/?offline` and no Python or PostgreSQL process. The bundle contains local images and needs no external fonts or API keys. Keep this demo on loopback.

| Local API | Output |
|---|---|
| GET /v1/incidents | Recorded shift IDs, time bounds and model version |
| GET /v1/incidents/{id} | SQL summaries, windows, rule findings, traces and scoped thumbnails |
| GET /v1/incidents/{id}/evidence/{trace_id} | One visible trace and paired samples, or 404 |
| POST /v1/predict | Live inference on raw PNG or JPEG bytes, maximum 4 MB and four megapixels. Does not write to replay history. |

## Verification

Run from the repository root with seed 61 loaded and the server running. Database checks include a rolled-back cutoff and timeout fixture. Browser tests use Edge by default. Set `BROWSER_CHANNEL` to `chrome` to select installed Chrome.

```powershell
$env:INCIDENTIQ_TEST_DB = '1'
python -m uv run --no-sync pytest -q
npm.cmd --prefix web run lint
Set-Location web
.\node_modules\.bin\playwright.cmd test --workers=1 --reporter=line
```

Open **Investigation report** to inspect the [recorded investigation](INVESTIGATION.md) for a shift. The report uses a fixed cutoff. The live timeline can show a different window. The rules assume a matched clean reference and stable traffic, which may be unavailable in future shifts.
