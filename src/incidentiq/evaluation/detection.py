"""Fit on healthy shifts and join private schedules only for offline scoring."""

import hashlib
import json
import random
from pathlib import Path
from statistics import median
from typing import Any

import matplotlib
import numpy as np
import torch
from psycopg.types.json import Jsonb

from incidentiq.detection.models import Detectors, eligible, fit
from incidentiq.detection.windows import Window, aggregate, alerts
from incidentiq.observability.capture import persist
from incidentiq.simulator.shifts import MODES, generate
from incidentiq.storage.replay import DB, connect

ROOT = Path("artifacts/detection")
SEEDS = (61, 62, 63)
Row = dict[str, Any]


def collect(
    db: DB, cache: Row, first: int, modes: list[str]
) -> tuple[list[list[Window]], list[Row]]:
    streams = []
    private = []
    for seed, mode in enumerate(modes, first):
        _, runs, truth = generate(cache, seed, experiment=mode)
        run = runs[0]
        rows = run["rows"]
        snapshot = persist(db, run)
        windows = aggregate(rows, run["start"])
        streams.append(windows)
        observed = {
            "clean": not any(
                r["config"] != 1 or r["status"] != "ok" or r["crop"] != r["reference"]
                for r in rows
            ),
            "blur": any(r["crop"] != r["reference"] for r in rows),
            "threshold": any(r["threshold"] > cache["threshold"] for r in rows),
            "timeout": any(r["status"] == "timeout" for r in rows),
        }
        private.append({**truth[0], "snapshot": snapshot, "verified": observed[mode]})
    return streams, private


def summarize(events: list[list[int]], truth: list[Row]) -> Row:
    hits = {mode: 0 for mode in MODES[1:]}
    misses = []
    delays = []
    false_alarms = []
    for times, case in zip(events, truth, strict=True):
        if case["mode"] == "clean":
            if times:
                false_alarms.append(case["run"])
            continue
        # Confirmation occurs when the second window closes, never at its start.
        onset = case["onset"]
        delay = next((t - onset for t in times if onset < t <= onset + 90), None)
        if delay is None:
            misses.append(case["run"])
        else:
            delays.append(delay)
            hits[case["mode"]] += 1
    return {
        "hits": hits,
        "detected": len(delays),
        "misses": misses,
        "false_alarms": false_alarms,
        "median_delay_s": median(delays) if delays else None,
    }


def evaluate(
    db: DB, models: Detectors, seed: int, test: list[list[Window]], truth: list[Row]
) -> Row:
    scores, residuals = models.score(test)
    events = {
        k: [
            alerts(shift, series, models.thresholds[k])
            for shift, series in zip(test, values, strict=True)
        ]
        for k, values in scores.items()
    }
    # Store public scores before looking at the expected fault or onset.
    db.execute("""CREATE TABLE IF NOT EXISTS detector_windows(
        snapshot text,version text, start_s int, eligible boolean, scores jsonb,residuals jsonb,
        PRIMARY KEY(snapshot,version,start_s))""")
    folder = ROOT / str(seed)
    version = hashlib.sha256(
        b"".join(
            (folder / name).read_bytes()
            for name in ("settings.json", "autoencoder.pt", "forest.pkl")
        )
    ).hexdigest()
    with db.cursor() as cur:
        cur.executemany(
            "INSERT INTO detector_windows VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            [
                (
                    truth[i]["snapshot"],
                    version,
                    w.start,
                    w.eligible,
                    Jsonb({k: float(s[i, j]) for k, s in scores.items()})
                    if w.eligible
                    else None,
                    Jsonb(residuals[i, j].tolist()) if w.eligible else None,
                )
                for i, shift in enumerate(test)
                for j, w in enumerate(shift)
            ],
        )
    np.savez_compressed(
        folder / "windows.npz",
        rule=scores["rule"],
        forest=scores["forest"],
        autoencoder=scores["autoencoder"],
        residuals=residuals,
        eligible=eligible(test),
    )
    (folder / "events.json").write_text(json.dumps(events))
    return {
        "version": version,
        "thresholds": models.thresholds,
        "results": {name: summarize(e, truth) for name, e in events.items()},
    }


def plot(fitted: dict[int, Detectors]) -> None:
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 3, figsize=(10, 3.3), sharey=True, layout="constrained")
    for ax, (seed, m) in zip(axes, fitted.items(), strict=True):
        ax.plot(range(1, 41), m.curve, label=["Training", "Validation"])
        ax.set(title=f"Seed {seed}", xlabel="Epoch")
        ax.grid(alpha=0.2)
    axes[0].set_ylabel("Mean squared error")
    axes[-1].legend()
    fig.savefig(ROOT / "learning.png", dpi=150)
    plt.close(fig)


def main() -> None:
    torch.set_num_threads(1)
    ROOT.mkdir(parents=True, exist_ok=True)
    path = Path("artifacts/vision/predictions.json")
    cache = json.loads(path.read_text())
    with connect() as db:
        training, _ = collect(db, cache, 1000, ["clean"] * 30)
        validation, _ = collect(db, cache, 2000, ["clean"] * 10)
    fitted = {}
    for seed in SEEDS:
        m = fit(training, validation, seed)
        m.save(ROOT / str(seed))
        fitted[seed] = m
        print("Frozen", seed, m.thresholds, flush=True)
    plot(fitted)
    modes = list(MODES) * 25
    random.Random(61).shuffle(modes)
    with connect() as db:
        test, truth = collect(db, cache, 3000, modes)
        (ROOT / "private.json").write_text(json.dumps(truth))
        report = {
            "cache": hashlib.sha256(path.read_bytes()).hexdigest(),
            "ineligible": [
                int((~eligible(x)).sum()) for x in (training, validation, test)
            ],
            "failed_injections": [
                case["run"] for case in truth if not case["verified"]
            ],
            "seeds": {s: evaluate(db, m, s, test, truth) for s, m in fitted.items()},
        }
    (ROOT / "scorecard.json").write_text(json.dumps(report, indent=2))
    print("Saved", ROOT / "scorecard.json")


if __name__ == "__main__":
    main()
