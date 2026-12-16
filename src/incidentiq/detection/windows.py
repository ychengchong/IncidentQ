"""Station measurements only. Times are window starts in elapsed seconds."""

from dataclasses import dataclass
from datetime import datetime
from statistics import median
from typing import Any

import numpy as np

FEATURES = (
    "review",
    "timeout",
    "sharpness",
    "confidence",
    "p95_ms",
    "backlog",
    "requests_per_second",
)


@dataclass(frozen=True)
class Window:
    start: int
    count: int
    values: tuple[float | None, ...]

    @property
    def missing(self) -> list[bool]:
        return [v is None for v in self.values]

    @property
    def eligible(self) -> bool:
        return self.count >= 10


def aggregate(rows: list[dict[str, Any]], start: datetime) -> list[Window]:
    buckets: list[list[dict[str, Any]]] = [[] for _ in range(36)]
    for row in rows:
        index = int((row["ts"] - start).total_seconds() // 10)
        if 0 <= index < len(buckets):
            buckets[index].append(row)
    windows = []
    for i, group in enumerate(buckets):
        n = len(group)
        if not n:
            windows.append(Window(i * 10, 0, (None,) * len(FEATURES)))
            continue
        ok = [r for r in group if r["status"] == "ok"]
        times = [r["latency_ms"] for r in ok if r["latency_ms"] is not None]
        sharp = [r["sharpness"] for r in group if r["sharpness"] is not None]
        scores = [r["score"] for r in ok if r["score"] is not None]
        windows.append(
            Window(
                i * 10,
                n,
                (
                    sum(r["route"] == "review" for r in group) / n,
                    sum(r["status"] == "timeout" for r in group) / n,
                    median(sharp) if sharp else None,
                    median(scores) if scores else None,
                    float(np.percentile(times, 95)) if times else None,
                    max(group, key=lambda r: r["ts"])["backlog"],
                    n / 10,
                ),
            )
        )
    return windows


def alerts(windows: list[Window], scores: np.ndarray, threshold: float) -> list[int]:
    """Return confirmation times. Each subsequent confirmation extends the merge interval."""
    events: list[int] = []
    previous = last_confirmation = -100
    for w, score in zip(windows, scores, strict=True):
        if not w.eligible or not score > threshold:
            previous = -100
            continue
        if w.start == previous + 10:
            now = w.start + 10
            if now - last_confirmation > 60:
                events.append(now)
            last_confirmation = now
        previous = w.start
    return events


def limit(shifts: list[list[Window]], scores: np.ndarray) -> float:
    """Lowest strict cutoff with zero two-window alerts on healthy validation."""
    peaks: list[float] = []
    for windows, series in zip(shifts, scores, strict=True):
        peaks.extend(
            min(series[i - 1], series[i])
            for i in range(1, len(windows))
            if windows[i].eligible
            and windows[i - 1].eligible
            and windows[i].start - windows[i - 1].start == 10
        )
    if not peaks:
        raise ValueError("No eligible validation pairs")
    return float(max(peaks))
