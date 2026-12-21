# Station architecture

The unit of work is one component crop. The inspection line, faults and follow-up traffic are simulated. The live endpoint classifies a supplied crop independently. It cannot rewrite recorded incident evidence.

| Boundary | Responsibilities |
|---|---|
| [Vision](../src/incidentiq/vision/predict.py) | Verify the selected checkpoint checksum, preprocess RGB crops, apply temperature scaling and route low scores. Native execution is in-process. Containers forward to a separate FastAPI worker without database credentials. |
| [Seed](../src/incidentiq/seed.py) | Verify the prediction cache, regenerate four shifts and initialize relational views, immutable telemetry, LangGraph tables, investigation exports and operator access. Repeated runs validate existing data. |
| [Storage](../src/incidentiq/storage/replay.py) | Enforce half-open visibility intervals and store scoped inspection and crop references. DDL is idempotent bootstrap SQL. LangGraph owns its checkpoint migrations. Future schema changes need explicit migration tests. |
| [Detection](../src/incidentiq/detection/windows.py) | Aggregate requests into windows, check eligibility and merge nearby confirmations. The dashboard shows a per-window explanation separately from the frozen investigation. |
| [Investigation](../src/incidentiq/investigation/graph.py) | Use a private in-memory MCP client/server session bound to a single snapshot. Verify evidence references on resolution and validate proposed actions. The graph has a four-call, eight-tool and 30-second budget. |
| [Retrieval](../src/incidentiq/investigation/retrieval.py) | Compile bounded search topics using PGlite, pgvector, hashed character features, text ranks and reciprocal-rank fusion. Verify the corpus fingerprint before reads. |
| [Recovery](../src/incidentiq/policy/controller.py) | Require an operator key, lock the incident, verify the saved checkpoint and bind decisions to version, action ID and proposal hash. Only the controller can run a paired simulator continuation. |
| [Web](../web/src/App.tsx) | React displays SQL-backed shifts or a static export. The separate standalone file embeds measured slices and simulated outcomes. |
| [Telemetry](../src/incidentiq/observability/service.py) | Separate current API timings from recorded shift gauges. Traces carry incident IDs. Metrics use route templates and bounded categories. |

## Trust boundaries

The simulator creates a private schedule for evaluation. The SQL view and snapshot cutoff restrict investigator reads. MCP cannot reach approval, credentials or simulator writes. Invalid output, conflicting evidence or a stale recording leads to abstention or refusal. Runbook passages are treated as data. Recorded choices are bound to prompt hashes. They are reproducibility fixtures, not an authentication mechanism.

The API and controller are in one trusted local process. PostgreSQL advisory locks, checkpoint comparisons, a unique terminal decision and append-only audit triggers protect against stale and duplicate decisions. Database owners retain administrative power. A single local operator key provides no multi-user identity, revocation workflow or production authorization model.

## Request paths

- GET /v1/incidents and GET /v1/incidents/{run_id} list and reconstruct shifts. GET /v1/incidents/{run_id}/evidence/{trace_id} scopes access to the same run.
- POST /v1/predict takes raw JPEG or PNG bytes. Live predictions are transient.
- POST /v1/incidents/{run_id}/investigations verifies a recorded graph against fresh reads. The dashboard reads precomputed reports from /investigations.json.
- GET /v1/incidents/{run_id}/recovery reads the latest state. POST to the proposals and reviews subpaths requires bearer authorization. The five-minute deadline is checked on demand and by a background sweep.
- GET /replay.json is the read-only shift export. GET /metrics, /healthz and /readyz expose operations signals.

The [specification](../TECH_SPEC.md) records design targets. The current API uses synchronous replay instead of a general asynchronous job service. No arbitrary tool server, live factory connection or paid model adapter is exposed.
