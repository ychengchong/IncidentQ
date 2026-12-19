"""Matched simulator continuations. Neither branch reads the scheduled fault end."""

import random
from datetime import timedelta
from typing import Any

from incidentiq.investigation.evidence import TOOLS, Row, Snapshot
from incidentiq.investigation.policy import Report, facts, validate

# Frozen before paired trials. Each window covers ten simulated seconds.
MIN_REQUESTS = 10
MAX_REVIEW = 0.05
MAX_TIMEOUT = 0.0


def proposal(snapshot: Snapshot, report: Report, cache_hash: str) -> Row:
    validate(snapshot, report)
    if report.status != "awaiting_approval" or not report.proposed_action:
        raise ValueError("No actionable diagnosis")
    f = facts({k: snapshot.get(k) for k in TOOLS})
    parameters = {
        "request_new_captures": {"capture": "paired_reference"},
        "restore_previous_threshold": {"threshold": f["old_cutoff"]},
        "route_to_fixture_worker": {"worker": "healthy_fixture"},
    }[report.proposed_action]
    return {
        "report": report.model_dump(mode="json"),
        "parameters": parameters,
        "cache_hash": cache_hash,
        "window_seconds": 10,
        "windows": 3,
        "min_requests": MIN_REQUESTS,
        "max_review": MAX_REVIEW,
        "max_timeout": MAX_TIMEOUT,
    }


def station(snapshot: Snapshot) -> Row:
    f = facts({k: snapshot.get(k) for k in TOOLS})
    return {
        "threshold": f["current_cutoff"],
        "capture": "current",
        "worker": "current",
        "degraded_fraction": f["sharpness_loss_count"] / f["requests"],
        "timeout_fraction": f["timeouts"] / f["requests"],
    }


def batch(snapshot: Snapshot, cache: Row) -> list[Row]:
    # Same new traffic and disturbance draws for both branches. Reuse cached
    # validation predictions, never the recorded post-cutoff timeline.
    rng = random.Random(snapshot.run + snapshot.cutoff.isoformat())
    entries = list(cache["entries"].values())
    return [
        {"sample": item, "blur": rng.random(), "delay": rng.random()}
        for item in rng.sample(entries, 60)
    ]


def measure(snapshot: Snapshot, state: Row, traffic: list[Row]) -> list[Row]:
    windows = []
    for i in range(3):
        rows = traffic[i * 20 : (i + 1) * 20]
        reviews = timeouts = 0
        for row in rows:
            blurred = (
                state["capture"] == "current"
                and row["blur"] < state["degraded_fraction"]
            )
            timeout = (
                state["worker"] == "current"
                and row["delay"] < state["timeout_fraction"]
            )
            score = row["sample"]["5" if blurred else "0"]["score"]
            reviews += int(timeout or score < state["threshold"])
            timeouts += int(timeout)
        n = len(rows)
        windows.append(
            {
                "start": (snapshot.cutoff + timedelta(seconds=i * 10)).isoformat(),
                "requests": n,
                "reviews": reviews,
                "timeouts": timeouts,
                "healthy": n >= MIN_REQUESTS
                and reviews <= MAX_REVIEW * n
                and timeouts <= MAX_TIMEOUT * n,
            }
        )
    return windows


def simulate(snapshot: Snapshot, plan: Row, traffic: list[Row]) -> dict[str, Any]:
    expected = proposal(
        snapshot, Report.model_validate(plan["report"]), plan["cache_hash"]
    )
    if any(plan.get(k) != value for k, value in expected.items()):
        raise ValueError("Unexpected simulator parameters")
    before = station(snapshot)
    after = {**before, **plan["parameters"]}
    control = measure(snapshot, before, traffic)
    treated = measure(snapshot, after, traffic)
    recovered = all(w["healthy"] for w in treated) and not all(
        w["healthy"] for w in control
    )
    return {
        "control": control,
        "treated": treated,
        "before": before,
        "applied": after,
        "final": after if recovered else before,
        "simulated_seconds": 30,
        "recovered": recovered,
        "rolled_back": not recovered,
        "handoff": ""
        if recovered
        else "Engineer review required. Check throughput, persistent faults and the untreated comparison.",
    }
