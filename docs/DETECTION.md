# Detector scorecard

**Keep the review-rate rule for the simulator.** It detected 73 of 75 fault shifts (97.3%) with a median delay of 20 simulated seconds. None of 25 healthy shifts raised an alert. The 162 cached validation crops all cleared the clean cutoff, so this experiment gives the rule unusually favorable conditions. Test normal review traffic on new development sessions before relying on the rule elsewhere.

[Reproduce the run](reproduce.md#reproduce-milestone-4) · [Replay guide](REPLAY.md) · [Vision model](MODEL_CARD.md)

## Held-out simulated shifts

Each fault column counts detected shifts out of 25. Healthy counts shifts with at least one false alert. Delay is the median time to the first confirmed alarm during the 90-second intervention, including a window closing at the end. Misses stay in the sensitivity denominator. Each model seed sees identical streams. The deterministic rule is reported once.

| Detector | Blur | Threshold | Timeout | Total / 75 | Missed | Healthy / 25 | Delay |
|---|---:|---:|---:|---:|---:|---:|---:|
| Review rule | 24 | 24 | 25 | 73 | 2 | 0 | 20 s |
| Isolation Forest 61 | 24 | 1 | 0 | 25 | 50 | 2 | 20 s |
| Isolation Forest 62 | 24 | 0 | 0 | 24 | 51 | 1 | 20 s |
| Isolation Forest 63 | 24 | 0 | 0 | 24 | 51 | 1 | 20 s |
| Autoencoder 61 | 19 | 23 | 16 | 58 | 17 | 6 | 20 s |
| Autoencoder 62 | 24 | 24 | 23 | 71 | 4 | 1 | 30 s |
| Autoencoder 63 | 24 | 24 | 24 | 72 | 3 | 1 | 25 s |

Of 3,600 test windows, 414 had fewer than ten observations. In the two rule misses, a threshold change and a blur shift, low traffic prevented any adjacent pair of eligible windows during the intervention. No failed injection was excluded. The tree ensemble cannot split on features that remain constant in healthy training, including timeout and review fractions. Autoencoder results varied substantially with initialization. Treat the three seeds as a stability check on the same 100 sessions.

## Protocol

- Reuse the actual milestone 3 validation predictions. No vision test images enter detector training or scoring. Repeated crops, inferred capture groups and replayed timings limit generalization. These numbers measure simulated shift detection only.
- Generate 30 healthy training shifts (seeds 1000–1029), 10 healthy validation shifts (2000–2009) and 100 held-out shifts (3000–3099). Shuffle the balanced test schedule with seed 61. Each shift contains 720 requests in six minutes. Ten-second loads alternate in shuffled order between 20 minus and 20 plus a swing of 0, 4, 8 or 12. Each run starts with an empty queue.
- Use a randomized ten-second onset from 120 through 180 seconds. Vary the affected fraction, blur radius (3 or 5 pixels) and raised cutoff across runs. Healthy shifts have a sham interval. Timeout requests have a simulated 150 ms delay, missing prediction and automatic diversion to review. Only the offline evaluator joins event times to the withheld schedule.
- Aggregate half-open UTC windows into review and timeout fractions, median sharpness, median successful confidence, p95 successful latency, final backlog and requests per second. Explicit timeouts count toward traffic. Missing values retain masks. An empty interval emits a telemetry warning. Sparse or absent windows break alert streaks. Training excluded 180 of 1,080 windows and validation excluded 36 of 360.
- Fit medians, means and scales on eligible healthy training windows. Append the seven missingness indicators to the seven standardized inputs. Fit 100 isolation trees and a PyTorch 14 → 8 → 3 → 8 → 14 autoencoder with ReLU hidden layers and linear output. Train 40 epochs with Adam, learning rate 0.003 and batches of 64. Score by negative forest sample score or mean squared reconstruction error. Save each squared residual in feature order followed by mask order.
- Freeze each cutoff at the largest adjacent eligible pair minimum on healthy validation, requiring strict exceedance. This gives zero alerts on the ten calibration shifts, with limited resolution. The rule also applies a floor of the training median plus three median absolute deviations. Both floor and validation cutoff were zero. Two consecutive eligible exceedances confirm an alert. Confirmations within 60 seconds of the last one share an incident.

![Training and validation reconstruction errors for the three seeds](detection-learning.png)

## Audit trail

The recorded prediction cache SHA-256 was `097567fb2433aaaca813c4850cbd5281d78af44ff196f127c18c2b76f73b01b5`. Timing measurements on a fresh machine may differ. Local `scorecard.json` records misses, false alerts, failed injections, cutoffs and model version hashes. Per-seed folders contain the scaling parameters, learning curves, model files, raw window scores, residuals, eligibility and alert times. Keep private schedules and checkpoints outside Git.

OpenTelemetry SDK spans use simulated completion times and the recorded or simulated duration. Each request includes a correlated structured log. The local PostgreSQL tables `telemetry_snapshots` and `detector_windows` retain sanitized observations and versioned scores. Content-addressed JSONL snapshots under `artifacts/telemetry/` include configuration changes and metrics. No remote exporter runs during replay. The replay gauges aggregate all visible shifts. Online service metrics are separate. Its peak backlog covers every request, whereas the chart samples the end of each window. The optional [monitoring profile](deployment.md) provisions Prometheus, Grafana and Jaeger.
