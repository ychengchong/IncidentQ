"""Replay frozen, label-free decision tapes. Join private schedules only for scoring."""

import asyncio
import gzip
import hashlib
import json
import logging
import random
from collections import Counter
from datetime import timedelta
from pathlib import Path

import numpy as np

from incidentiq.detection.windows import aggregate, alerts
from incidentiq.evaluation.detection import summarize
from incidentiq.evaluation.investigation import summary
from incidentiq.investigation.evidence import Row, freeze
from incidentiq.investigation.graph import METHODS, investigate
from incidentiq.investigation.model import Recorded
from incidentiq.investigation.policy import PUBLIC
from incidentiq.observability.capture import records
from incidentiq.seed import CACHE, CHECKSUM, FIXTURES
from incidentiq.simulator.shifts import MODES, generate


def detection(events: list[list[int]], truth: list[Row]) -> Row:
    result = summarize(events, truth)
    tp = result["detected"]
    fp = len(result.pop("false_alarms"))
    fn = len(result.pop("misses"))
    healthy = sum(c["mode"] == "clean" for c in truth)
    return {
        **result,
        "fp": fp,
        "fn": fn,
        "tn": healthy - fp,
        "precision": tp / max(1, tp + fp),
        "recall": tp / max(1, tp + fn),
        "f1": 2 * tp / max(1, 2 * tp + fp + fn),
    }


async def evaluate() -> Row:
    logging.disable(logging.INFO)
    raw = CACHE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != CHECKSUM:
        raise ValueError("Use the matching release prediction cache")
    cache = json.loads(raw)
    tapes = json.loads(gzip.decompress((FIXTURES / "decisions.json.gz").read_bytes()))
    modes = list(MODES) * 25
    random.Random(61).shuffle(modes)
    attempts = []
    events = []
    truth = []
    correct = abstain = 0
    reasons: Counter[str] = Counter()
    for seed, mode in enumerate(modes, 3000):
        images, shifts, private = generate(cache, seed, experiment=mode)
        run = shifts[0]
        windows = aggregate(run["rows"], run["start"])
        times = alerts(
            windows, np.array([w.values[0] for w in windows], dtype=float), 0.0
        )
        events.append(times)
        signals = [dict(event, run_id=run["id"]) for event in records(run)]
        case = private[0]
        truth.append(case)
        onset = case["onset"]
        expected = "healthy" if mode == "clean" else PUBLIC[mode]
        snap = freeze(
            run["id"],
            run["rows"],
            run["start"] + timedelta(seconds=onset + 60),
            images,
            signals,
        )
        for method in METHODS:
            calls = tapes[run["id"] + method]
            outcome = await investigate(snap, method, Recorded(calls))
            if outcome["failure"] or outcome["calls"] != calls:
                raise ValueError(f"Recording mismatch for {seed} {method}")
            attempts.append({**outcome, "expected": expected})
        first = next((t for t in times if onset < t <= onset + 90), None)
        if mode != "clean" and first is not None:
            cutoff = run["start"] + timedelta(seconds=min(first + 20, onset + 90))
            early = freeze(run["id"], run["rows"], cutoff, images, signals)
            report = (await investigate(early, "rules", Recorded([])))["report"]
            correct += report["cause"] == expected
            abstain += report["cause"] == "unknown"
            if report["cause"] == "unknown":
                reason = (
                    "short history"
                    if cutoff - run["start"] < timedelta(seconds=180)
                    else "unconfirmed"
                )
                reasons[mode + " " + reason] += 1
    return {
        "detection": detection(events, truth),
        "diagnosis": summary(attempts),
        "first_alert_rules": {
            "reasons": dict(reasons),
            "correct": correct,
            "abstentions": abstain,
            "faults": 75,
        },
    }


def recovery(rows: list[Row]) -> Row:
    result = {}
    for mode in MODES:
        group = [r for r in rows if r["mode"] == mode]
        result[mode] = {
            "trials": len(group),
            "actions": sum(r["acted"] for r in group),
            "resolved": sum(bool(r.get("recovered")) for r in group),
            "control_healthy": sum(
                all(w["healthy"] for w in r["control"]) for r in group if r["acted"]
            ),
        }
    return result


if __name__ == "__main__":
    report = asyncio.run(evaluate())
    report["recovery"] = recovery(
        json.loads(Path("artifacts/recovery.json").read_text())
    )
    path = Path("artifacts/release.json")
    path.write_text(json.dumps(report, indent=2))
    expected = json.loads(Path("docs/benchmark.json").read_text())["release_replay"]
    for name, result in report["diagnosis"].items():
        expected["diagnosis"][name]["ms"] = result["ms"]
    if expected != report:
        raise ValueError(
            "Measurements differ from the frozen release. Inspect artifacts/release.json."
        )
    print(path, report["detection"], report["first_alert_rules"])
    print({k: v["correct"] for k, v in report["diagnosis"].items()}, report["recovery"])
