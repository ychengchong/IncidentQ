"""Six-minute matched shifts. Only this generator knows the intervention schedule."""

import hashlib
import random
from datetime import UTC, datetime, timedelta
from typing import Any

MODES = ("clean", "blur", "threshold", "timeout")
DEADLINE_MS = 100


def generate(
    cache: dict[str, Any], seed: int = 61, *, experiment: str | None = None
) -> tuple[dict[str, str], list[dict[str, Any]], list[dict[str, Any]]]:
    rng = random.Random(seed)
    entries = cache["entries"]
    keys = list(entries)
    rng.shuffle(keys)
    original = cache["threshold"]
    raised = sorted(v["0"]["score"] for v in entries.values())[round(0.18 * len(keys))]
    onset = rng.randint(12, 18) * 10
    # Independent benchmark sessions use variable, balanced ten-second loads.
    counts = [20] * 36
    severity = 0.2
    radius = "5"
    if experiment is not None:
        if experiment not in MODES:
            raise ValueError("Unknown shift")
        swing = rng.choice([0, 4, 8, 12])
        counts = [20 - swing, 20 + swing] * 18
        rng.shuffle(counts)
        severity = rng.uniform(0.10, 0.26)
        raised = sorted(v["0"]["score"] for v in entries.values())[
            int(severity * len(keys))
        ]
        radius = rng.choice(["3", "5"])
    times = [10 * b + 10 * j / n for b, n in enumerate(counts) for j in range(n)]
    samples: dict[str, str] = {}

    def store(view: dict[str, Any]) -> str:
        ref = hashlib.sha256(view["jpeg"].encode()).hexdigest()[:24]
        samples[ref] = view["jpeg"]
        return ref

    runs = []
    truth = []
    start = datetime(2026, 1, 12, 8, tzinfo=UTC)
    for number, mode in enumerate(MODES if experiment is None else (experiment,)):
        run = f"R{seed}{number + 1}" if experiment is None else f"S{seed}"
        begin = start + timedelta(minutes=10 * number)
        backlog = 0
        rows = []
        injected = []
        for i, offset in enumerate(times):
            active = onset <= offset < onset + 90
            key = keys[i % len(keys)]
            pair = entries[key]
            selected = rng.random()
            blur = (
                mode == "blur"
                and active
                and (
                    i % 5 != 0
                    if experiment is None
                    else selected < min(1.0, severity * 5)
                )
            )
            timeout = mode == "timeout" and active and selected < severity
            change = mode == "threshold" and active
            current = pair[radius if blur else "0"]
            reference = pair["0"]
            cutoff = raised if change else original
            review = timeout or current["score"] < cutoff
            backlog = max(
                0, backlog - int(i == 719 or times[i + 1] // 5 > offset // 5)
            ) + int(review)

            trace = f"{run}-{i + 1:04}"
            if blur or change or timeout or (mode == "clean" and active):
                injected.append(trace)
            rows.append(
                {
                    "run_id": run,
                    "trace_id": trace,
                    "ts": begin + timedelta(seconds=offset),
                    "bucket": int(offset // 10),
                    "prediction": None if timeout else current["prediction"],
                    "score": None if timeout else current["score"],
                    "crop": store(current),
                    "reference": store(reference),
                    "sharpness": current["sharpness"],
                    "reference_sharpness": reference["sharpness"],
                    "latency_ms": DEADLINE_MS + 50
                    if timeout
                    else current["latency_ms"],
                    "threshold": cutoff,
                    "config": 2
                    if change
                    else (3 if mode == "threshold" and offset >= onset + 90 else 1),
                    "route": "review" if review else "automatic",
                    "backlog": backlog,
                    "status": "timeout" if timeout else "ok",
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
