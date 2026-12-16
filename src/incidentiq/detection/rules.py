"""Explain one completed window using observed evidence only."""

from statistics import median
from typing import Any


def diagnose(
    rows: list[dict[str, Any]], baseline: list[dict[str, Any]]
) -> dict[str, Any]:
    def finding(
        title: str, reason: str, next_check: str, ref: str | None = None
    ) -> dict[str, Any]:
        return {"title": title, "reason": reason, "next": next_check, "ref": ref}

    failed = [r for r in rows if r.get("status") == "timeout"]
    if (
        len(rows) >= 10
        and failed
        and baseline
        and all(
            r.get("trace_id")
            and r.get("latency_ms", 0) is not None
            and r.get("latency_ms", 0) > 100
            and r.get("score") is None
            and r.get("route") == "review"
            for r in failed
        )
    ):
        return finding(
            "Inference timeout",
            f"{len(failed)} of {len(rows)} requests exceeded the 100 ms deadline. No prediction was available for these requests.",
            "Inspect the timeout trace and check worker latency before rerouting.",
            failed[0]["trace_id"],
        )
    if (
        len(rows) < 10
        or not baseline
        or any(r.get("status") != "ok" for r in rows + baseline)
        or any(
            r.get(k) is None
            for r in rows + baseline
            for k in (
                "score",
                "sharpness",
                "reference_sharpness",
                "latency_ms",
                "threshold",
                "route",
                "trace_id",
                "config",
            )
        )
    ):
        return finding(
            "Insufficient evidence",
            "Traffic or measurements are missing.",
            "Escalate for complete inspection records.",
        )
    original = baseline[0]["threshold"]
    reviews = [r for r in rows if r["route"] == "review"]
    prior = sum(r["score"] < original for r in rows)
    typical = median(r["latency_ms"] for r in baseline)
    ratio = median(r["sharpness"] / max(0.001, r["reference_sharpness"]) for r in rows)
    changed = [
        r
        for r in rows
        if r["threshold"] > original and r["config"] != baseline[0]["config"]
    ]
    slow = median(r["latency_ms"] for r in rows) > 1.5 * typical
    witnesses = [r for r in changed if original <= r["score"] < r["threshold"]]
    if not slow and witnesses and ratio >= 0.8 and prior < len(reviews):
        witness = witnesses[0]
        return finding(
            "Threshold increased",
            f"The cutoff rose from {original:.2%} to {witness['threshold']:.2%}. The old setting would flag {prior} of these {len(rows)} requests instead of {len(reviews)}.",
            "Compare the settings and request approval before restoring the earlier cutoff.",
            witness["trace_id"],
        )
    if not slow and ratio < 0.4 and all(r["threshold"] == original for r in rows):
        sample = min(
            reviews or rows,
            key=lambda r: r["sharpness"] / max(0.001, r["reference_sharpness"]),
        )
        return finding(
            "Image blur likely",
            f"Median relative sharpness was {ratio:.2%} of the paired reference. The cutoff held at {original:.2%} and inference time stayed stable.",
            "Compare the paired crops and request fresh captures.",
            sample["trace_id"],
        )
    if (
        not reviews
        and not slow
        and ratio >= 0.8
        and all(r["threshold"] == original for r in rows)
    ):
        return finding(
            "Normal operation",
            "Every inspection cleared the cutoff. Sharpness and response time are stable.",
            "Continue monitoring the next window.",
            rows[0]["trace_id"],
        )
    return finding(
        "Inconclusive",
        "The available signals do not isolate a single cause.",
        "Escalate for a timing and configuration check.",
    )
