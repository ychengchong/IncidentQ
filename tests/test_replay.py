"""Generated records are test fixtures only and never enter evaluation."""

from typing import Any

import pytest

from incidentiq.detection.rules import diagnose
from incidentiq.simulator.shifts import generate


def fixture() -> dict[str, Any]:
    entries = {}
    for i in range(20):
        entries[str(i)] = {
            k: {
                "score": score,
                "latency_ms": 20.0,
                "prediction": "sample",
                "sharpness": sharp,
                "jpeg": k + str(i),
            }
            for k, score, sharp in [("0", 0.6 + i * 0.01, 100.0), ("5", 0.3, 1.0)]
        }
    return {
        "version": "fixture",
        "checkpoint": "fixture",
        "threshold": 0.5,
        "entries": entries,
    }


def test_deterministic_matched_shifts() -> None:
    first = generate(fixture())
    assert first == generate(fixture())
    _, runs, schedule = first
    start = schedule[0]["onset"] * 2
    for run, title in zip(
        runs,
        [
            "Normal operation",
            "Image blur likely",
            "Threshold increased",
            "Inference timeout",
        ],
        strict=True,
    ):
        rows = run["rows"]
        assert len(rows) == len({r["trace_id"] for r in rows}) == 720
        assert rows[-1]["ts"] < run["cutoff"]
        assert all("mode" not in r and "onset" not in r for r in rows)
        selected = rows[start : start + 20]
        result = diagnose(selected, rows[:20])
        assert result["title"] == title
        assert result["ref"] in {r["trace_id"] for r in selected}
        assert (
            diagnose(rows[start + 180 : start + 200], rows[:20])["title"]
            == "Normal operation"
        )
    assert [r["score"] for r in runs[0]["rows"]] == [
        r["score"] for r in runs[2]["rows"]
    ]


def test_missing_and_conflicting_signals() -> None:
    _, runs, schedule = generate(fixture())
    start = schedule[0]["onset"] * 2
    baseline = runs[0]["rows"][:20]
    selected = runs[1]["rows"][start : start + 20]
    assert diagnose(selected[:9], baseline)["ref"] is None
    selected[0]["score"] = None
    assert diagnose(selected, baseline)["title"] == "Insufficient evidence"
    for row in selected:
        row.update(score=0.2, threshold=0.9, config=2)
    assert diagnose(selected, baseline)["title"] == "Inconclusive"


def test_telemetry_matches_timeouts_and_cutoff() -> None:
    pytest.importorskip("opentelemetry.sdk")
    pytest.importorskip("psycopg")
    from incidentiq.observability.capture import records

    _, runs, _ = generate(fixture())
    run = runs[3]
    run["cutoff"] = run["rows"][480]["ts"]
    events = records(run)
    requests = [e for e in events if e["kind"] == "request"]
    assert len(requests) == 480
    errors = [e for e in requests if e["log"]["level"] == "ERROR"]
    expected = [r for r in run["rows"][:480] if r["status"] == "timeout"]
    assert expected and [r["trace_id"] for r in expected] == [
        e["trace_id"] for e in errors
    ]
    assert all(r["score"] is None and r["prediction"] is None for r in expected)
    assert all(
        e["span"]["status"] == "ERROR"
        and e["span"]["end_ns"] - e["span"]["start_ns"] == 150_000_000
        for e in errors
    )
    assert not any("scheduled" in str(e) or "onset" in str(e) for e in events)
