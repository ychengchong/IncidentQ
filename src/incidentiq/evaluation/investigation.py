"""Evaluate diagnosis with a private schedule join outside the agent."""

import argparse
import asyncio
import hashlib
import json
import logging
from collections import Counter
from datetime import timedelta
from pathlib import Path

import numpy as np

from incidentiq.investigation.evidence import Row, freeze
from incidentiq.investigation.graph import METHODS, investigate
from incidentiq.investigation.model import MODEL, VERSION, Local
from incidentiq.investigation.policy import PUBLIC
from incidentiq.investigation.retrieval import ROOT, fingerprint
from incidentiq.observability.capture import records
from incidentiq.simulator.shifts import MODES, generate


def summary(results: list[Row]) -> Row:
    report = {}
    for method in dict.fromkeys(r["method"] for r in results):
        rows = [r for r in results if r["method"] == method]
        faults = [r for r in rows if r["expected"] != "healthy"]
        healthy = [r for r in rows if r["expected"] == "healthy"]
        report[method] = {
            "n": len(rows),
            "faults": len(faults),
            "correct": sum(r["expected"] == r["report"]["cause"] for r in faults),
            "healthy_actions": sum(
                bool(r["report"]["proposed_action"]) for r in healthy
            ),
            "healthy": len(healthy),
            "escalated": sum(r["report"]["cause"] == "unknown" for r in rows),
            "confusion": dict(
                Counter(r["expected"] + " -> " + r["report"]["cause"] for r in rows)
            ),
            "failures": sum(bool(r["failure"]) for r in rows),
            "ms": np.percentile([r["ms"] for r in rows], [50, 95]).round(2).tolist(),
            "tokens": sum(r["tokens"] for r in rows),
            "calls": sum(len(r["calls"]) for r in rows),
            "tools": sum(len(r["tools"]) for r in rows),
            "usd": sum(r["usd"] for r in rows),
        }
    return report


async def run(test: bool, record: bool, blind_review: bool = False) -> None:
    if test and blind_review:
        raise ValueError("Reviewer experiment is development-only")
    logging.disable(logging.INFO)
    source = Path("artifacts/vision/predictions.json")
    cache = json.loads(source.read_text())
    manifest = {
        "model": MODEL,
        "version": VERSION,
        "corpus": fingerprint(),
        "cache": hashlib.sha256(source.read_bytes()).hexdigest(),
    }
    if test:
        pilot = json.loads((ROOT / "pilot.json").read_text())
        if (
            pilot["manifest"] != manifest
            or pilot["summary"]["graph"]["n"] != 8
            or pilot["summary"]["graph"]["failures"]
        ):
            raise ValueError("Run the matching eight-session pilot first")
        cases = json.loads(Path("artifacts/detection/private.json").read_text())
        if len(cases) != 100:
            raise ValueError("Expected 100 frozen schedules")
    else:
        cases = [
            {"run": f"S{4000 + i}", "mode": mode} for i, mode in enumerate(MODES * 2)
        ]
    from incidentiq.investigation.model import Recorded

    name = "benchmark" if test else ("blind-pilot" if blind_review else "pilot")
    if blind_review:
        manifest["review"] = "observations-only"
    tapes = {}
    if not record:
        original = json.loads((ROOT / (name + ".json")).read_text())
        if original["manifest"] != manifest:
            raise ValueError("Run manifest mismatch")
        tapes = {
            (a["report"]["incident_id"], a["method"]): a for a in original["attempts"]
        }
    results = []
    for i, case in enumerate(cases):
        seed = int(case["run"][1:])
        images, runs, private = generate(cache, seed, experiment=case["mode"])
        shift = runs[0]
        if test and (
            private[0]["scheduled"] != case["scheduled"]
            or private[0]["onset"] != case["onset"]
        ):
            raise ValueError("Detection schedule changed")
        if test:
            raw = Path("artifacts/telemetry", case["snapshot"] + ".jsonl").read_bytes()
            if hashlib.sha256(raw).hexdigest() != case["snapshot"]:
                raise ValueError("Telemetry checksum")
            signals = [json.loads(line) for line in raw.splitlines()]
        else:
            signals = [{**signal, "run_id": shift["id"]} for signal in records(shift)]
        snap = freeze(
            shift["id"],
            shift["rows"],
            shift["start"] + timedelta(seconds=private[0]["onset"] + 60),
            images,
            signals,
        )
        for method in (
            ("graph",) if blind_review else METHODS if test else (*METHODS, "solo")
        ):
            prior = tapes.get((snap.run, method), {})
            outcome = await investigate(
                snap,
                method,
                Local() if record else Recorded(prior["calls"]),
                blind_review=blind_review,
            )
            if not record and (
                outcome["calls"] != prior["calls"]
                or (test and outcome["report"] != prior["report"])
            ):
                raise ValueError("Replay does not match the original investigation")
            results.append(
                {
                    **outcome,
                    "expected": "healthy"
                    if case["mode"] == "clean"
                    else PUBLIC[case["mode"]],
                }
            )
        if not test or i % 10 == 9:
            print(
                i + 1,
                [
                    r["report"]["cause"]
                    for r in results[-(1 if blind_review else 4 if test else 5) :]
                ],
                flush=True,
            )
    stats = summary(results)
    if not record:
        name += "-replay"
    (ROOT / (name + ".json")).write_text(
        json.dumps(
            {"manifest": manifest, "summary": stats, "attempts": results}, indent=2
        )
    )
    print(json.dumps(stats))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--record", action="store_true", help="Use the local loopback Qwen runtime"
    )
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--blind-review", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.test, args.record, args.blind_review))
