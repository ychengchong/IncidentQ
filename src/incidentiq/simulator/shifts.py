"""Six-minute matched shifts. Only this generator knows the intervention schedule."""

import hashlib
import random
from datetime import UTC, datetime, timedelta
from typing import Any


def generate(
    cache: dict[str, Any], seed: int = 61
) -> tuple[dict[str, str], list[dict[str, Any]], list[dict[str, Any]]]:
    rng = random.Random(seed)
    entries = cache["entries"]
    keys = list(entries)
    rng.shuffle(keys)
    original = cache["threshold"]
    raised = sorted(v["0"]["score"] for v in entries.values())[round(0.18 * len(keys))]
    onset = rng.randint(12, 18) * 10
    samples: dict[str, str] = {}

    def store(view: dict[str, Any]) -> str:
        ref = hashlib.sha256(view["jpeg"].encode()).hexdigest()[:24]
        samples[ref] = view["jpeg"]
        return ref

    runs = []
    truth = []
    start = datetime(2026, 1, 12, 8, tzinfo=UTC)
    for number, mode in enumerate(("clean", "blur", "threshold")):
        run = f"R{seed}{number + 1}"
        begin = start + timedelta(minutes=10 * number)
        backlog = 0
        rows = []
        injected = []
        for i in range(720):
            offset = i / 2
            active = onset <= offset < onset + 90
            key = keys[i % len(keys)]
            pair = entries[key]
            blur = mode == "blur" and active and i % 5 != 0
            change = mode == "threshold" and active
            current = pair["5" if blur else "0"]
            reference = pair["0"]
            cutoff = raised if change else original
            review = current["score"] < cutoff
            backlog = max(0, backlog - int(i % 10 == 9)) + int(review)

            trace = f"{run}-{i + 1:04}"
            if blur or change or (mode == "clean" and active):
                injected.append(trace)
            rows.append(
                {
                    "run_id": run,
                    "trace_id": trace,
                    "ts": begin + timedelta(seconds=offset),
                    "bucket": i // 20,
                    "prediction": current["prediction"],
                    "score": current["score"],
                    "crop": store(current),
                    "reference": store(reference),
                    "sharpness": current["sharpness"],
                    "reference_sharpness": reference["sharpness"],
                    "latency_ms": current["latency_ms"],
                    "threshold": cutoff,
                    "config": 2
                    if change
                    else (3 if mode == "threshold" and offset >= onset + 90 else 1),
                    "route": "review" if review else "automatic",
                    "backlog": backlog,
                    "status": "ok",
                }
            )
        truth.append({"run": run, "mode": mode, "onset": onset, "scheduled": injected})
        runs.append(
            {
                "id": run,
                "start": begin,
                "cutoff": begin + timedelta(minutes=6),
                "model": cache["version"],
                "checkpoint": cache["checkpoint"],
                "rows": rows,
            }
        )
    return samples, runs, truth
