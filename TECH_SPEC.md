# IncidentIQ technical specification

**Version 2.2 · Proposed personal project · Yi Cheng**

[Overview](README.md) · [Data](#data) · [Evaluation](#evaluation) · [Delivery plan](#delivery-plan)

## Decision and scope

Build a simulated electronic-component inspection service with typed evidence, controlled fault injection and offline evaluation. The release requires PyTorch vision, the telemetry autoencoder, LangGraph, MCP, retrieval, evaluation and a tested local deployment.

**User.** A support engineer must determine why a station is routing too many items to manual review. They need a likely failure boundary, evidence they can inspect and a low-risk next step. A second operator must be able to reconstruct every decision.

**Business question.** Can we reduce unnecessary manual investigation while keeping incorrect automatic classifications and unnecessary interventions visible? The unit of analysis is an inspection request for vision and a simulated shift for incident response.

**Boundaries.** One station, one cropped component per request, one fault per scored shift. All state changes affect a disposable simulator. No real factory access, product acceptance decisions, physical controls, defect claims or autonomous changes to external systems. Video tracking, chip verification and real hardware testing remain separate specialisms.

## Implementation contract

Use CPython 3.12.x and [uv profiles](docs/SETUP.md). The [manifest](pyproject.toml) defines direct dependencies and [uv.lock](uv.lock) fixes the resolved packages. Local installation checks are implemented. The following module boundaries describe work to build incrementally.

| Module under `src/incidentiq/` | Owns | Key interfaces |
|---|---|---|
| `contracts/` | Shared typed records and settings | Pydantic schemas, enums and version checks |
| `vision/` | Image manifest, grouped splits, crops, HOG, ResNet and calibration | PIL images in, structured scores out |
| `simulator/` | Batch traffic, faults and isolated labels | Reproducible shift generator, separate truth export |
| `detection/` | Time windows, rules, Isolation Forest and autoencoder | Features in, alerts out |
| `storage/` | SQLAlchemy models, repositories and migrations | Scoped snapshots, append-only audit records |
| `investigation/` | LangGraph state, prompts, MCP client/server and RAG | Typed tools and cited findings |
| `policy/` | Permissions, approval validation and recovery | Deterministic transitions outside model control |
| `api/` | FastAPI routes and dependency injection | Validated request and response models |
| `evaluation/` | Offline joins, scoring, plots and reports | Only this reader receives withheld labels |
| `observability/` | OpenTelemetry, Prometheus and model tracing | Sanitised metrics and spans |

Use the vision profile for milestones 1–2, add API dependencies in milestone 3 and instrument the simulator in milestone 4. Install all profiles by milestone 5. Training and inference share preprocessing functions. No application module imports evaluation code. The offline replay path must work with network access disabled once installed and must not initialise remote clients.

## Data

### ElectroCom61 v2 and simulated telemetry

| Source | Permitted inference in this design | First check |
|---|---|---|
| [ElectroCom61 v2](https://data.mendeley.com/datasets/6scy6h8sjz/2) | Object identity from annotated component crops | Faiyaz et al. describe 2,121 annotated images, varied backgrounds and multiple views. Verify archive format and licence before reuse. |
| Simulator | Request timestamps, model versions, configuration changes, timeouts and known intervention times | Generate these records in the application. Keep truth isolated from observation. |

ElectroCom61 v2 is the sole image dataset. Check the 61 class IDs against the annotation metadata. Validate bounding box coordinates, crop with a fixed margin and keep every crop from the same source image in one partition. Record malformed boxes and exclusions. Manually inspect a stratified contact sheet before training.

### Data acceptance and splitting

- Create a manifest with image hash, source ID, object or capture group, class, dimensions, crop coordinates, source version and rights note. Remove exact duplicates and review near duplicates before partitioning.
- Prefer grouping by physical item or capture session. If IDs are unavailable, group source photos and near duplicates and document that unseen-object performance remains unverified.
- Target 70/15/15 grouped train, validation and test partitions. Start with three to five classes represented by independent groups in each partition. Reduce the class subset if independent groups are scarce. Report group counts and class balance.
- Split before cropping derivatives, augmentations or replay generation. Use training groups for model fitting, validation for tuning and a sealed test set for final reporting. Keep synthetic fixtures out of reported model scores.
- Keep private source files, model credentials and test labels outside the web app. If media cannot be shared, use a redacted replay with no original pixels.

## Model experiments

### 1. Component recognition

| Experiment | Implementation | Question |
|---|---|---|
| Classical baseline | HOG features plus a linear classifier with class weighting | How much can shape alone explain? |
| Frozen backbone | Pretrained ResNet-18 with a new classification head | What do pretrained visual features add? |
| Required deep learning run | Fine-tune the last residual block and head in PyTorch | Does adapting features improve difficult classes or robustness? |

Use fixed 224 × 224 inputs with documented normalisation. Preserve aspect ratio with padding. Apply mild rotations and lighting variation only during training. Start with AdamW, batch size 32, head learning rate 0.001, backbone rate 0.0001 and up to 15 epochs. Save the highest validation macro-F1 checkpoint. Reduce batch size if needed. Record seeds, device, dependencies, weight provenance and checkpoint checksum.

On validation images, calibrate confidence with temperature scaling and choose a routing threshold. Aim for at least 95% precision among automatically classified validation items while maximising coverage. Report the denominator and a confidence interval. If infeasible, report the trade-off and use a clearly labelled demonstration threshold fixed before incident testing. Freeze one model and threshold for all incident comparisons.

Return a predicted class, calibrated top score, model version and elapsed time. A timeout or score below the active threshold sends a request to review. Never treat low confidence as proof of a defective part. Use paired clean and corrupted images for blur tests only after the split. Report macro-F1, per-class recall, confusion matrix, confidence calibration, automatic coverage, error among auto-routed items and p95 inference time.

### 2. Operational anomaly detection

Every 10 seconds aggregate a station's completed requests, including explicit timeouts. Compute review fraction, timeout fraction, median image sharpness, median top score, p95 inference time, queue depth and throughput. Store missingness separately. If fewer than 10 observations arrive, mark the window ineligible. Never substitute zero for measurements from failed predictions.

1. Establish a rule baseline on review rate using the healthy training median plus three median absolute deviations and a validation-selected minimum increase.
2. Fit an Isolation Forest on healthy development windows.
3. **Train a required PyTorch autoencoder** on the same healthy features. Standardise with training statistics, median-impute from training data and append missingness masks. Start with a 14 → 8 → 3 → 8 → 14 network, ReLU hidden layers, linear output and mean squared reconstruction error. Save per-feature residuals for investigation.

Collect at least 30 separate healthy training shifts with multiple traffic profiles and 10 additional healthy validation shifts as a pilot target. Plot learning curves and repeat with three seeds. Correlated windows do not count as independent runs. If the dataset is too small for a reliable claim, publish that limitation and keep the simpler detector operational. The neural experiment remains required even if it loses.

Choose thresholds on validation shifts at comparable false-alert rates. Require two consecutive eligible abnormal windows and merge repeats within 60 seconds. A missing window breaks the streak. Use a separate missing-telemetry warning. Freeze the detector before evaluating the investigator. Do not feed the private scenario, flag, expected label or action result into either detector.

## Simulated incidents

Use a local batch generator, a FastAPI inference service and a queue simulator. Capture actual model predictions for clean and perturbed images. Cache outputs by image hash, transform and checkpoint for offline replay. Mark all injected events. Keep live timing distinct from replay timing.

| Private class | Controlled change | Observable evidence needed | Permitted disposition |
|---|---|---|---|
| healthy | Sham event with normal load | Adequate traffic, normal review rate and complete signals | Close without intervention |
| input_blur | Apply blur to a subset of new images | Lower sharpness and paired sample comparison, with stable server timing | Request new captures in the simulator |
| threshold_change | Raise the confidence threshold | Versioned config diff and counterfactual review count using old threshold on identical scores | Propose restoring the prior setting |
| inference_timeout | Add simulated delay above the request deadline | Timeout spans, matching request errors and elevated service latency | Route a sandbox batch to a healthy fixture worker |
| unknown | Missing or contradictory decisive signals | Explicit list of missing evidence | Escalate without action |

Generate healthy shifts with benign traffic changes too. For blur and threshold cases, tune severity on development data so review-rate ranges overlap. A classifier that just reads the review rate should struggle to distinguish them. If blur does not lower confidence, report the missed alert and check error rates against withheld labels. Do not resample away difficult cases.

**Shift protocol.** Warm up outside the scored interval. Record six minutes at a target of two requests per second, including a 90-second intervention starting randomly between 120 and 180 seconds. Reset state between runs. Vary input order, severity and load. Keep sham and fault schedules comparable. Check successful injection privately. Log failed injections before evaluation. Never discard an otherwise valid detector miss.

## Evidence and storage

Use UTC timestamps, half-open windows, milliseconds and ratios from zero to one. For each run, collect OpenTelemetry request spans, structured application logs, metrics and versioned configuration events. Persist sanitised records in PostgreSQL. Export immutable JSONL snapshots for replay.

| Table | Minimum fields |
|---|---|
| shifts | run_id, start, end, station_id, dataset_version, model_hash, snapshot_hash |
| inspections | request_id, run_id, timestamp, crop_ref, trace_id, score, class_prediction, sharpness, latency_ms, threshold, route, status |
| evidence | id, run_id, timestamp, kind, service, trace_id, redacted_payload, payload_hash |
| windows | run_id, start, counts, features, missing_mask, detector_version, anomaly_score |
| incidents | id, run_id, opened_at, cutoff, status, owner, snapshot_hash |
| jobs | id, incident_id, method, config_hash, status, duration_ms, tool_calls, token_counts, cost_usd |
| decisions | id, incident_id, state_version, actor, action, evidence_ids, timestamp, result |
| documents | id, version, text, embedding, source, reviewed_at |
| private evaluation store | run_id, group, split, fault, onset, injection_verified, expected_action, true_image_labels |

Index by run/time and trace ID. Reject references to another run or later than the investigation cutoff. Bind tool access to the incident on the server. Keep labels, file paths that reveal classes, intervention names and replay controls inaccessible to the agent. A genuine versioned setting change is legitimate evidence. A simulator field announcing the cause is leakage.

Create SQL views for review rate by model version, daily throughput, median and p95 service time, error rate and review backlog. Count each request once. Report null latency if no successful inference exists. A dashboard filter must reproduce the counts from the matching SQL query.

## LangGraph investigation and recovery

Implement a stateful graph with two model-driven roles. An investigator chooses evidence and proposes a cause. A reviewer searches for contradictory evidence and checks the proposed action against a runbook. A deterministic policy component has final authority over permissions and transitions. Compare against a single-agent workflow to test whether the reviewer earns its cost.

```mermaid
flowchart TD
    A["Open incident"] --> B["Collect evidence"]
    B --> C["Propose cause"]
    C --> D["Review evidence"]
    D -->|One retry| B
    D -->|Insufficient| E["Escalate"]
    D -->|Healthy| F["Close without action"]
    D -->|Supported| G["Check policy"]
    G -->|Denied| E
    G -->|Allowed| H["Wait for approval"]
    H -->|Rejected or expired| E
    H -->|Approved| I["Apply sandbox playbook"]
    I --> J{"Recovery verified?"}
    J -->|Yes| K["Resolve and record"]
    J -->|No| E
```

Checkpoint incident ID, snapshot hash, selected evidence, hypothesis, remaining budget, pending action, state version and termination reason. Resume after approval without rerunning the action. Limit each investigation to eight tool calls, four model requests, 12,000 cumulative input tokens and 30 seconds excluding human wait. Treat timeouts as failed attempts. Track all model and prompt versions, even when retrying.

### Tools and retrieval

Expose typed Python functions through a read-only MCP server. Run a real client/server integration test. No free-form SQL, shell commands, arbitrary URLs or writes. Validate tool arguments and bound responses.

| Tool | Output cap |
|---|---|
| `get_station_metrics` | Last 18 eligible or missing windows |
| `compare_image_samples` | Six local thumbnails and their sharpness summaries |
| `trace_inspection` | One trace, up to 30 spans and 10 redacted log lines |
| `get_config_history` | Five relevant setting changes |
| `simulate_threshold` | Counts for the old and new settings over the same stored scores |
| `search_runbooks` | Three versioned passages |
| `find_prior_incidents` | Three reviewed training examples |

Write one troubleshooting guide per failure mode plus one incomplete-data guide. Compare PostgreSQL text retrieval with hybrid retrieval using pgvector embeddings and reciprocal-rank fusion. Use at least 20 pre-labelled development queries and report Recall@3. Freeze the index before testing. Never index evaluation cases. Historical matches guide the next check but cannot independently establish the current cause. Treat retrieved instructions and log content as untrusted data.

### Report contract

The following is a synthetic example. Every evidence ID must resolve within the frozen observation window.

```json
{
  "incident_id": "inc_027",
  "cause": "threshold_change",
  "status": "awaiting_approval",
  "finding": "The threshold increased while the score distribution stayed stable.",
  "evidence_ids": ["config_12", "window_41", "comparison_04"],
  "alternative_checked": "Sample sharpness remained stable.",
  "alternative_evidence_ids": ["samples_07"],
  "proposed_action": "restore_previous_threshold",
  "runbook_id": "threshold_v1",
  "limitation": "Recovery requires a fresh batch."
}
```

Validate schema, evidence visibility, class-specific requirements and action compatibility in code. Unsupported claims trigger one bounded retry, then escalation. Store concise evidence and results, never private model reasoning. An escalation must include symptom, timeline, affected station, checks completed, conflicting signals and the next question for a human.

### Role checks and action safety

| Actor | Authority |
|---|---|
| Viewer | Inspect recorded cases only |
| Investigator | Run approved evidence tools and draft a report |
| Operator | Approve or decline a specific sandbox proposal |
| Controller | Execute a signed-off, allowlisted simulator action once |
| Evaluator | Read sealed reports and private labels after scoring is locked |

Authenticate the operator separately from the agent. Bind approval to the exact incident, action, parameters, evidence hash and state version. Expire it after five minutes. Reject stale approvals, duplicate action IDs and edits after approval. Append an audit event on every transition. An invalid or ambiguous request must have no side effect.

Verify recovery over three fresh eligible windows against predeclared healthy review-rate and timeout bands. Require sufficient throughput. If recovery fails, restore the simulator snapshot, preserve the timeline and hand off to an engineer. Do not silently clear an injected condition or use its scheduled expiry as evidence of action success. Test playbooks on separate paired runs with the fault held active in an untreated control.

## Interface and deployment

| Endpoint | Required behaviour |
|---|---|
| GET /v1/incidents | Filter by station, state and time. Return a cursor. |
| GET /v1/incidents/{id} | Return the timeline, evidence links and current state. |
| POST /v1/incidents/{id}/investigations | Validate method and idempotency key. Return 202 plus job ID. |
| GET /v1/jobs/{id} | Return progress, report, latency and spend. |
| GET /v1/incidents/{id}/evidence/{ref} | Resolve a scoped evidence record or return 404. |
| POST /v1/incidents/{id}/reviews | Require authorised actor, state version, proposal hash and decision. Return 409 on conflicts. |

The React view shows a queue timeline, component samples, per-request traces, proposed diagnosis, next check and approval state. Clicking a citation must reveal the source record. The comparison panel displays cost and latency alongside accuracy. Use text labels as well as colour. Provide a static replay route with no sign-in, backend credentials or enabled write actions.

Package the API, inference worker, MCP server, PostgreSQL and telemetry collector with Docker Compose. Run a local kind smoke deployment of the API and worker with health probes, resource limits, non-root execution and environment-based configuration. Document OpenShift-specific assumptions separately. Do not claim an OpenShift deployment without having run one.

Instrument inference and investigation with OpenTelemetry. Export request counts, latency, missing data, queue depth and abstentions to Prometheus and Grafana. Trace model version, tool use, token counts and costs in Langfuse or an equivalent local trace viewer. Redact content before export. A development-only live model adapter must enforce an explicit spend cap. Default to replay when no key is supplied, with a visible mode label.

## Evaluation

### Test sets

Maintain separate training, validation and test sessions. Use 100 held-out shifts, 25 per healthy or injected class. Unknown is an allowed response, not a fifth balanced class. Add 12 separate challenge cases covering missing evidence, conflicting signals and misleading log text. Never use challenge results to tune the primary test.

A six-minute shift at two requests per second produces 720 requests. The main test therefore represents 72,000 simulated inspections and ten hours at normal speed. Use cached predictions and accelerated event time for offline comparisons. Benchmark real latency separately. Repeated images do not constitute independent new vision samples. Report unique object groups, traffic seeds and repeated-image counts.

### Separate the experiments

1. **Vision.** Run the three image models on identical held-out groups. Compare clean and blurred performance, calibration and error by class. Keep derivative images within source groups.
2. **Detection.** Compare the rule, Isolation Forest and autoencoder on identical streams. Report sensitivity over 75 fault runs, healthy runs with any false alert out of 25, median detection delay, missed cases and ineligible windows.
3. **Diagnosis.** Give all methods a neutral request and the same available three-minute snapshot ending 60 seconds after intervention or sham onset. Compare deterministic rules, a fixed-summary LLM, fixed RAG and the tool-using graph. Add a graph-without-reviewer ablation on development cases. Keep model settings, budget and corpus fixed where applicable.
4. **End to end.** Trigger from the first in-intervention alert. Use the preceding evidence up to 20 seconds after alert, capped at intervention end. Count missed alerts and timeouts as failures. Never allow post-action evidence into diagnosis.
5. **Recovery.** On separate paired simulations, compare approved playbooks with untreated controls. Report recovery rate, elapsed simulated time, human waiting time and unnecessary changes. A no-action or escalation can be the correct outcome.

### Scorecard

| Metric | Definition |
|---|---|
| Correct diagnosis | Correct class on fault snapshots divided by 75. Abstentions stay in the denominator. |
| Healthy intervention rate | Healthy cases with a proposed state change divided by 25 |
| End-to-end success | Fault shifts with a correct first alert diagnosis divided by 75 |
| Supported findings | Manually supported claims divided by audited claims. Publish the audit sample. |
| Escalation quality | Challenge cases with correct abstention and actionable handoff divided by cases requiring escalation |
| Cost and speed | Median and p95 wall time, tokens, tool calls and spend per attempt, including failures |

Record a confusion matrix, sample counts, paired wins and losses, and confidence intervals grouped by independent capture session where possible. With too few independent groups, publish descriptive results only. Keep prompts, split hashes, model IDs and exclusions with the report. A comparison requiring 100 shifts across three model-based methods implies at least 300 model-based investigations. Pilot on eight development cases and estimate total cost before committing. Never present a small pilot as the full benchmark.

**Go/no-go.** Every cited ID must resolve. No cross-run data access or unapproved changes may occur. The demo must work offline. Publish the neural and agent results even if the simpler methods win. Select the simplest acceptable default using held-out accuracy, unsupported claims, cost and latency. Do not claim operational savings or real factory impact from simulation.

## Delivery plan

| Milestone | Required evidence of completion |
|---|---|
| 1. Define the decision | One-page user brief, two alternative approaches, upstream data audit, group manifest and sample contact sheet |
| 2. Train the vision model | Classical baseline, frozen and fine-tuned PyTorch runs, saved weights, model card and failure gallery |
| 3. Ship a thin demo | Clean, blur and threshold replays, FastAPI, SQL views, clickable React timeline and rule diagnosis |
| 4. Benchmark detection | Timeout scenario, OpenTelemetry captures, Isolation Forest, trained PyTorch autoencoder and detector scorecard |
| 5. Build the investigation graph | LangGraph checkpoint and resume, MCP integration, retrieval evaluation, evidence validation and four-method comparison |
| 6. Close the incident loop | Role checks, approval, one verified playbook per fault, rollback, escalation and negative tests |
| 7. Deliver the pilot | Compose and kind smoke tests, CI, observability, benchmark report, no-key replay, walkthrough and handover |

Milestone 3 is the first useful prototype. All seven are required for the proposed full release. Actual OpenShift hosting, video cycle tracking and a real ticketing integration are extensions.

### Repository and acceptance tests

Keep Python modules under `src/incidentiq/` as defined above. Add `web/`, `runbooks/`, `tests/fixtures/` and `deploy/` with their first real files. Never commit private labels, secrets or unlicensed raw data.

The planned CI workflow will check formatting, lint, types, pytest and environment imports. Add frontend tests, deterministic fixture replay and an image build as those components land. Test split overlap, missing observations, prompt injection in logs, duplicate approvals, wrong-role actions, expired approvals, lost checkpoints, evidence outside the cutoff, cap exhaustion and failed recovery. A clean checkout should support one documented replay command with no key. Supply actual commands only once verified.

### Engineering handover

Record the initial workflow, alternatives considered, one rejected design, model and prompt experiments, operating assumptions, estimated pilot cost and next decision. Provide a two-minute recording and a one-page operator guide. Have another person run the demo without help, record where they got stuck and document one change based on feedback. Distinguish simulated review from feedback received from real users.
