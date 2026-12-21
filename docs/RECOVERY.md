# Operator guide and recovery results

## Review a proposal

1. Follow [milestone 6 setup](reproduce.md#reproduce-milestone-6). Open [SQL replay](http://127.0.0.1:8061/) on the same machine. Select **Image blur** or **Timeout**, then **Investigation report**. Check the cited evidence and the report cutoff.
2. Copy the contents of the local `artifacts/operator.key` file into **Operator key**. Select **Open review**. Check the setting and expiry. Opening a review starts the five-minute clock. Reopening it keeps the original deadline.
3. Choose **Approve and verify** to run one sandbox batch or **Decline** to escalate. Closing the dialog leaves the decision pending. An expired proposal cannot be approved. The running API checks for expired proposals every ten seconds and also checks the deadline when processing a decision.
4. Inspect the result. Each ten-second window needs at least ten requests, at most 5% manual reviews and zero timeouts. All three windows must pass and at least one untreated window must fail. Otherwise the controller restores the previous state, retains both timelines and escalates for engineering review. The original shift remains unchanged.

A decision is final for that shift. If the response is interrupted, reopen the report to read the saved outcome. The heading shows the historical diagnosis at cutoff. The sandbox panel shows the current decision. The healthy and escalated reports have no controls. The [offline replay](http://127.0.0.1:8061/replay) never asks for credentials.

## What is authorised

A viewer reads reports. The investigator has seven read-only tools. Only a holder of the local bearer key can open a proposal or decide it. The browser retains the key in component memory while reviewing. Use this single-operator setup only on loopback with trusted local users. It provides no per-person identity or protection against someone who can read the key or administer the database.

The API validates the recorded graph report against the current scoped snapshot and binds the action ID, report, parameters, evidence, prediction cache, version, deadline and verification policy into a SHA-256 digest. It rejects edits, ambiguous requests, stale versions and repeated decisions. PostgreSQL serialises decisions by incident. A separate LangGraph recovery checkpoint pauses before execution. The controller requires the matching approval event before it runs. The checkpoint, audit transitions and resulting simulator state commit together. The simulator is a disposable continuation of the shift. No MCP tool can submit a decision.

| Route | Purpose |
|---|---|
| `GET /v1/incidents/{id}/recovery` | Read the latest state |
| `POST /v1/incidents/{id}/proposals` | Open the bound proposal using the snapshot hash |
| `POST /v1/incidents/{id}/reviews` | Submit the action ID, version, proposal hash and approve or decline decision |

## Paired experiment

The [evaluation](../src/incidentiq/evaluation/recovery.py) uses 40 separate shifts, S6000 through S6039. A rules diagnosis supplies each candidate. Simulated operators approve immediately in a transaction that is rolled back after evaluation. No live dashboard proposal is consumed. Local results are in `artifacts/recovery.json`.

| Condition | Playbook | Actions | Verified recoveries | Untreated recoveries |
|---|---|---:|---:|---:|
| Blur | Request paired clean captures | 10 | 10/10 | 0/10 |
| Raised cutoff | Restore the earlier threshold | 10 | 10/10 | 0/10 |
| Timeout | Route to the healthy fixture worker | 10 | 10/10 | 0/10 |
| Healthy | Leave unchanged | 0 | — | — |

Every treated run took 30 simulated seconds. Operator waiting time was set to zero. There were zero unnecessary changes on ten healthy shifts. No human response times were measured.

Each pair uses the same 60 fresh requests, with cached validation predictions sampled without replacement within that batch. The simulator holds the observed threshold, blur frequency and timeout frequency fixed in the control, using identical random draws for treatment. Blur uses the cached radius-five view. The original fault schedule cannot expire during verification. These are new requests over reused images. Clean references and the fixture worker are idealised. Recovery of review and timeout rates does not establish classifier correctness, queue clearance or real-world savings.

The [investigation benchmark](INVESTIGATION.md) remains separate. The graph diagnosed only 47/75 faults. Its escalated threshold example stays escalated in the dashboard even though an independently validated rules proposal can exercise that playbook in evaluation.
