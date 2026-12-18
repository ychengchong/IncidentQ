"""Build reports from validated local observations, never free-form claims."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from .evidence import TOOLS, Row, Snapshot

Cause = Literal["healthy", "blur", "threshold", "timeout", "unknown"]
CAUSES: tuple[Cause, ...] = ("healthy", "blur", "threshold", "timeout", "unknown")
ACTIONS: dict[str, str | None] = {
    "healthy": None,
    "unknown": None,
    "blur": "request_new_captures",
    "threshold": "restore_previous_threshold",
    "timeout": "route_to_fixture_worker",
}
PUBLIC = {
    "healthy": "healthy",
    "blur": "input_blur",
    "threshold": "threshold_change",
    "timeout": "inference_timeout",
    "unknown": "unknown",
}


class Report(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    incident_id: str
    snapshot_hash: str
    cutoff: str
    station: str = "Station 01"
    cause: str
    status: Literal["closed", "awaiting_approval", "escalated"]
    finding: str
    evidence_ids: tuple[str, ...]
    alternative_checked: str
    alternative_evidence_ids: tuple[str, ...]
    proposed_action: str | None
    runbook_id: str
    limitation: str
    next_question: str
    timeline: str


def facts(data: dict[str, Row]) -> Row:
    metrics, samples, trace, history, counts = [data.get(k, {}) for k in TOOLS]
    windows = metrics.get("windows", [])
    changes = history.get("changes", [])
    total = sum(w["count"] for w in windows[-6:])
    confidence = counts.get("count")
    timeouts = sum(w["timeouts"] for w in windows[-6:])
    return {
        "requests": total,
        "reviews": sum(w["review"] for w in windows[-6:]),
        "timeouts": timeouts,
        "sharpness_loss_count": samples.get("degraded"),
        "old_cutoff": changes[0]["threshold"] if changes else None,
        "current_cutoff": changes[-1]["threshold"] if changes else None,
        "old_reviews": counts.get("old_reviews"),
        "new_reviews": counts.get("new_reviews"),
        "trace_status": trace.get("status"),
        "trace_ms": trace.get("latency"),
        "complete": bool(
            metrics.get("complete")
            and len(windows) == 18
            and total >= 60
            and samples.get("pairs")
            and samples.get("measured") == total
            and confidence == total - timeouts
            and trace.get("trace_id")
            and trace.get("spans")
            and trace.get("logs")
            and trace.get("latency") is not None
            and changes
        ),
    }


def supported(data: dict[str, Row]) -> Cause:
    f = facts(data)
    if not f["complete"]:
        return "unknown"
    changed = f["current_cutoff"] > f["old_cutoff"]
    stable = f["current_cutoff"] == f["old_cutoff"]
    degraded = f["sharpness_loss_count"] > 0
    failed = f["timeouts"] > 0
    if sum([changed, degraded, failed]) > 1:
        return "unknown"
    if (
        failed
        and stable
        and f["trace_status"] == "timeout"
        and f["trace_ms"] > 100
        and data[TOOLS[2]]["score"] is None
    ):
        return "timeout"
    if f["trace_status"] != "ok" or f["trace_ms"] > 100:
        return "unknown"
    if (
        changed
        and f["new_reviews"] > f["old_reviews"]
        and f["reviews"] == f["new_reviews"]
    ):
        return "threshold"
    if (
        degraded
        and stable
        and f["reviews"]
        and any(
            p["reference"] and p["sharpness"] < 0.4 * p["reference"]
            for p in data[TOOLS[1]]["pairs"]
        )
    ):
        return "blur"
    if not degraded and stable and not f["reviews"] and not failed:
        return "healthy"
    return "unknown"


def make_report(snapshot: Snapshot, cause: Cause, refs: list[str]) -> Report:
    data = {ref.partition("-")[2]: snapshot.resolve(ref) for ref in refs}
    if cause != "unknown" and (set(data) != set(TOOLS) or supported(data) != cause):
        raise ValueError("Missing or contradictory cited evidence")
    f = facts(data)
    finding = {
        "threshold": f"Cutoff rose from {f['old_cutoff']} to {f['current_cutoff']}. The same scores yield {f['old_reviews']} versus {f['new_reviews']} reviews.",
        "blur": f"{f['sharpness_loss_count']} paired crops lost over 60% of reference sharpness.",
        "timeout": f"{f['timeouts']} timeouts. The cited request took {f['trace_ms']} ms against a 100 ms deadline.",
        "healthy": "No reviews, timeouts or material sharpness loss in the last minute. The cutoff was stable.",
        "unknown": "Missing station measurements or paired records prevent a diagnosis."
        if not f["complete"]
        else f"Could not confirm one cause. Observed {f['timeouts']} timeouts and {f['sharpness_loss_count']} sharpness losses. Cutoff changed: {f['old_cutoff'] != f['current_cutoff']}.",
    }[cause]
    alt = {
        "blur": "No timeouts or threshold change.",
        "timeout": "The threshold stayed stable and paired sharpness did not collapse.",
        "threshold": "No timeouts or material loss of sharpness.",
        "healthy": "Configuration and timing were checked.",
        "unknown": "A competing explanation could not be excluded.",
    }[cause]
    return Report(
        incident_id=snapshot.run,
        snapshot_hash=snapshot.digest,
        cutoff=snapshot.cutoff.isoformat(),
        cause=PUBLIC[cause],
        status="escalated"
        if cause == "unknown"
        else ("closed" if cause == "healthy" else "awaiting_approval"),
        finding=finding,
        evidence_ids=tuple(refs),
        alternative_checked=alt,
        alternative_evidence_ids=tuple(
            snapshot.ref(k) for k in TOOLS[1:4] if k in data
        ),
        proposed_action=ACTIONS[cause],
        runbook_id=cause + "_v1",
        limitation="No simulator changes. Verify recovery on fresh data."
        if cause != "unknown"
        else "No action permitted. Check gaps or conflicts in the cited records.",
        next_question="Can an operator supply the missing traces, paired images and configuration history?"
        if cause == "unknown"
        else "",
        timeline=(
            f"Last minute of the 180-second snapshot: {f['reviews']} reviews among {f['requests']} requests."
            if TOOLS[0] in data
            else "No verified metrics before cutoff."
        ),
    )


def validate(snapshot: Snapshot, report: Report) -> None:
    cause = next((k for k in CAUSES if PUBLIC[k] == report.cause), None)
    if (
        cause is None
        or make_report(snapshot, cause, list(report.evidence_ids)) != report
    ):
        raise ValueError("Report conflicts with scoped evidence or allowed action")
