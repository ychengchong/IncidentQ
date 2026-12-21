# Operations runbook

## A review queue is growing

1. Check [readiness](http://127.0.0.1:8061/readyz), then Grafana scrape health and server errors. The health endpoint checks the process only. A ready service can still route every component to review.
2. On the dashboard select **Image blur**. The whole-shift banner reports the confirmed alert at 02:50. The selected window begins at 02:30 and may precede confirmation. Filter manual reviews and open **View evidence**. Compare paired sharpness, score, cutoff and elapsed time. Avoid inferring ground-truth accuracy from review rate.
3. Check **Investigation report** for the separate fixed cutoff, evidence IDs and recommendation. For trace inspection run `curl -X POST http://127.0.0.1:8061/v1/incidents/R612/investigations`. This verifies recorded decisions against current MCP evidence. It cannot issue a proposal. In Jaeger filter service incidentq by tag `incident.id=R612`. Inspect the tool spans and compare request trace IDs in the report with the dashboard. Separate requests have separate traces.
4. For blur, verify the paired reference. For threshold changes compare the same scores at both cutoffs. For timeouts compare failed traces against the 100 ms deadline. Successful p95 excludes failures. If the report escalates or evidence is missing, hand off the incident ID, cutoff, observations and open question. Never use a different shift's proposal.
5. If actionable, follow [operator review](RECOVERY.md). A declined, expired or rolled-back change needs engineering follow-up. Read the durable outcome after a network error before attempting another decision.

## Monitoring signals

Use the [monitoring profile](deployment.md#compose). Recorded gauges cover all visible shifts. Sharpness ratio is an input-quality indicator, not a statistical drift test. Online prediction metrics require model uploads. Tool and investigation histograms require an explicit replay request. Dashboard counts are cumulative. Empty panels can mean no events. Wait for at least two scrapes before reading rates.

| Symptom | Check and action |
|---|---|
| API unavailable | Inspect `docker compose ps -a` and local logs for db, api and worker. Verify password file access, network names and available memory. Check /healthz separately from /readyz. |
| Blank or stale dashboard | Check /v1/incidents, /investigations.json and /replay.json. Run seed again against the matching simulator database. Rebuild the web client for static export. |
| Seed reports mismatch | Preserve the existing database and artifacts. Use a separate clean checkout and empty database. Replacing a recording can invalidate audit evidence. |
| Upload returns 413, 422 or 503 | Use a JPEG or PNG up to 4 MB and four megapixels. For 503 check worker readiness, policy and checkpoint hash. Restart after a model change. |
| Approval returns 403 or 409 | Verify the local key belongs to this installation. Refresh state. Check expiry, snapshot hash, action version and existing final event. Do not bypass or reset the audit trail. |
| Missing spans or panels | Check the Prometheus target and /metrics. Verify the OTLP endpoint from inside the API network, then trigger a recorded investigation. Jaeger loses data on restart. |
| Kubernetes pod pending | Run `kubectl --context kind-incidentq -n incidentq get pods,pvc`. Inspect events and resource requests. Reload local images after rebuilding. |

Useful PromQL includes `sum by (status) (rate(incidentq_request_seconds_count[2m]))`, `incidentiq_replay_alerted_shifts`, `incidentq_tool_seconds_count{result="error"}` and `incidentq_recovery_events`. Count attempts using applied events and verified successes using resolved events. Escalations also include decisions that never executed. The database remains the per-incident audit source.
