# Local deployment

The native Windows setup, standalone demo, Docker Compose stack and local kind deployment passed local checks. Keep these services on loopback. Hosted CI and production deployments are outside this validation.

## Local validation

On 25 December 2026, Docker Desktop ran Linux containers with Engine 29.10.2 and Compose 5.8.1. The monitored stack passed the application smoke test and six Playwright tests. Grafana rendered the dashboard, Prometheus accepted all 14 queries, and Jaeger returned the R612 investigation with its MCP search span. Live model weights are optional and were excluded from this deployment test.

With kind 0.33.0, Kubernetes 1.37.0 and kubectl 1.37.1, all four deployments passed readiness and the port-forwarded smoke test. An additional startup test held PostgreSQL offline. The API waited in its init container, then seeded successfully after the database returned. All four pods showed zero restarts in that test. On a resource-constrained laptop, finish building images before creating the cluster. The first concurrent attempt timed out during control-plane initialization.

## Static walkthrough

Open [demo/index.html](../demo/index.html) directly after downloading the source. The directory is also the complete static site, with no absolute assets, application credentials or build step. To preview the same layout under HTTP run `python -m http.server 8070 --bind 127.0.0.1 --directory demo` and open [port 8070](http://127.0.0.1:8070/). To prepare Pages, use the contents of `demo/` as the site artifact. No publication job is enabled.

## Native development

Use 64-bit CPython 3.12, uv 0.13.15, Node 24 and local PostgreSQL 17 or 18 binaries. On Linux put the output of `pg_config --bindir` on PATH and run as a normal user. On Windows the helper also checks `PG_BIN`. Substitute `python -m uv` for `uv` or `npm.cmd` for `npm` if needed. Run at the repository root.

```sh
uv sync --locked --all-extras
npm --prefix web ci
uv run --no-sync python -m incidentiq.storage.local start
uv run --no-sync python -m incidentiq.seed
npm --prefix web run build
uv run --no-sync uvicorn incidentiq.api.app:app --host 127.0.0.1 --port 8061
```

Open the [SQL dashboard](http://127.0.0.1:8061/), [read-only export](http://127.0.0.1:8061/replay) or [guided demo](http://127.0.0.1:8061/demo/). Stop uvicorn with Ctrl+C and stop the simulator cluster with `uv run --no-sync python -m incidentiq.storage.local stop`. Use `npm --prefix web run dev` for hot reload with the API running. The integrated guided demo link requires the production build.

The native defaults are 127.0.0.1, port 55461, role incidentiq and database postgres. For a dedicated empty simulator database set PGHOST, PGPORT, PGUSER, PGDATABASE and INCIDENTQ_PASSWORD_FILE before both seed and startup. The latter points to a password file. Never target an operational database. Initialization needs DDL privileges.

## Compose

With a Linux container engine and Docker Compose v2 or later, allow space for CPU PyTorch and the Node build. No environment file is required.

```sh
docker compose config --quiet
docker compose up --build
```

A one-shot initializer writes random volume-backed passwords on first use. PostgreSQL has no published port. The worker runs without SQL credentials. The API waits for both dependencies, initializes the database, then starts uvicorn. Nginx serves the dashboard and proxies the API. Use the same links as above. In another terminal run `python scripts/smoke.py`. It checks readiness, the web routes, recorded alert, graph replay and metrics without issuing a decision.

To enable monitoring, copy [.env.example](../.env.example) to an ignored .env and uncomment OTEL_EXPORTER_OTLP_TRACES_ENDPOINT. Then run these commands.

```sh
docker compose --profile monitoring up --build -d
docker compose --profile monitoring ps
python scripts/smoke.py
python scripts/monitor.py
```

Run the application smoke test first to generate a recorded R612 investigation. The monitoring check queries every provisioned panel expression, verifies scrape health and the three alerting shifts, and checks Jaeger for the investigation and runbook search. Panels for unused features can remain empty.

Open [Grafana](http://127.0.0.1:3000/d/incidentq), [Prometheus](http://127.0.0.1:9090/targets) and [Jaeger](http://127.0.0.1:16686/). Grafana provides anonymous viewer access locally. Prometheus retains samples in a volume. Jaeger traces are ephemeral. The profile sends OTLP directly to Jaeger's collector. Without the endpoint variable the API exports no spans. See the [runbook](runbook.md).

Stop with `docker compose --profile monitoring down`. Keep the volumes together across restarts. Removing them destroys the database, checkpoints, decisions and local keys. The browser port can be changed with INCIDENTQ_PORT. Smoke and Playwright expect 8061.

## Local Kubernetes with kind

Requires Docker, Compose, kind and kubectl. Stop Compose first and reserve the cluster name incidentq for this disposable environment. The helper always targets context kind-incidentq. It creates a namespace and, only if absent, a random database Secret from an in-memory template sent on stdin. Never commit a populated Secret.

```sh
python scripts/kind.py create
python scripts/kind.py load
python scripts/kind.py deploy
python scripts/kind.py verify
python scripts/kind.py open
```

Load builds both images and imports them into kind. The API and worker use the same image with different entry points. PostgreSQL and application files have separate PVCs. Deploy restarts the local application workloads to pick up rebuilt tags. Verify waits for four rollouts, temporarily forwards the web service and runs the same smoke test. Open keeps that forward running. Visit [the dashboard](http://127.0.0.1:8061/) and [the API](http://127.0.0.1:8061/v1/incidents). Select **Image blur** or use **Guided demo** to inject a simulated incident. Ctrl+C stops forwarding. Only when finished, `python scripts/kind.py delete` removes this entire disposable cluster and its data.

OpenShift would require testing arbitrary UIDs, mounted volume permissions, image distribution, supported storage classes, TLS routes and cluster policy. These manifests use local tags and kind defaults. No OpenShift deployment has been attempted.

## Operator access and inference

For the native sandbox, use the generated local file `artifacts/operator.key` privately in the [review dialog](RECOVERY.md). For Compose or kind, first create a private ignored artifacts directory if needed. Copy the file into a new, protected local path using the matching command. The kind example uses a POSIX shell. Never paste its contents into a terminal log, recording or issue.

```sh
docker compose cp api:/app/artifacts/operator.key artifacts/compose.key
API_POD=$(kubectl --context kind-incidentq -n incidentq get pods -l app=api -o jsonpath='{.items[0].metadata.name}')
kubectl --context kind-incidentq -n incidentq cp "${API_POD}:/app/artifacts/operator.key" artifacts/kind.key
```

The default worker advertises recorded-only mode and returns 503 for valid image uploads without weights. For native live inference follow [model reproduction](reproduce.md#reproduce-milestone-2). For Compose place only policy.json and the selected checkpoint in a separate directory and set INCIDENTQ_MODEL_DIR to it. Recreate the worker. The kind example uses recorded mode. Submit one JPEG or PNG component crop with `curl --data-binary @crop.jpg http://127.0.0.1:8061/v1/predict`. The endpoint does not append to frozen shifts. For a separate native worker run `uv run --no-sync uvicorn incidentiq.api.app:worker --host 127.0.0.1 --port 8063`. Set INCIDENTQ_WORKER_URL to http://127.0.0.1:8063 only in the API process.

## Delivery checks

[CI](../.github/workflows/ci.yml) checks the locked Python and npm environments, seeds an isolated loopback PostgreSQL cluster, runs tests and replay, builds both images and attempts Compose and kind smoke tests. The [manual workflow](../.github/workflows/release.yml) builds versioned image archives and a static demo artifact on explicit dispatch. It never pushes to a registry or creates a GitHub release. No continuous deployment is configured.
