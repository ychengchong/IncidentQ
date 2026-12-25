# Engineering handover

Candidate v0.7.0-rc.1 builds on the milestone 6 approval controller. Native execution, offline replay, Compose, monitoring and local kind smoke tests passed. See [validation details](deployment.md#local-validation). Confirm the hosted workflow on the revision selected for release.

## Release notes

- Added a single-file offline workflow, three fault paths, paired outcomes and an automated walkthrough.
- Added a reproducible seed and decision replay without external model access. Original experiments remain separately reproducible.
- Added an optional inference service, readiness checks, read-only graph replay, bounded metrics, local OTLP tracing and monitoring configuration.
- Added Compose, kind manifests, CI checks and a manual versioned image archive workflow.
- Measured 43/75 first-alert diagnoses. The original fixed-time scores are unchanged. A smaller reviewer context is experimental.

## Ownership and change control

Keep the prediction cache, topic index, prompt hashes, SQL telemetry and reports consistent. Use a fresh database and checkout for regenerated model decisions. Preserve local operator files and audit storage. The bootstrap does not migrate arbitrary older schemas. Validate schema changes on a disposable copy before use. Model files, local recordings with private labels, secrets and full video stay outside Git.

Before a release, run the [native and container checks](deployment.md), [browser suite](demo.md) and [evaluation](benchmarks.md). Inspect the dashboards with actual requests and replay a read-only graph. Exercise approval and rejection on separate disposable incidents. Review the diff and redacted secret scan. Verify Linux runner behavior, image availability and resource limits. No registry or external deployment is configured.

Priorities are to investigate mixed-cutoff windows on development traffic, collect independent groups with healthy review noise, evaluate the new reviewer on new cases and replace shared operator access before any multi-user deployment. The [runbook](runbook.md) covers local failures.
