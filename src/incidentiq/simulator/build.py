"""Create offline observations and a separate private schedule."""

import argparse
import hashlib
import json
from pathlib import Path

from incidentiq.observability.capture import persist
from incidentiq.storage.replay import connect, read_run, save

from .shifts import generate


def build(seed: int) -> None:
    cache = json.loads(Path("artifacts/vision/predictions.json").read_text())
    crops, runs, truth = generate(cache, seed)
    root = Path("data/processed/replay")
    root.mkdir(exist_ok=True, parents=True)
    with connect() as db:
        save(db, crops, runs)
        for item in runs:
            persist(db, item)
        public = [read_run(db, r["id"]) for r in runs]
    (root / f"private-{seed}.json").write_text(json.dumps(truth))
    for run in public:
        if run is None:
            raise ValueError("Incomplete shift")
        print(run["id"], run["stats"], max(w["reviews"] for w in run["windows"]))
        payload = "".join(
            json.dumps(r, default=str, sort_keys=True) + "\n"
            for w in run["windows"]
            for r in w["records"]
        ).encode()
        path = root / (hashlib.sha256(payload).hexdigest() + ".jsonl")
        if not path.exists():
            with path.open("xb") as f:
                f.write(payload)
        if path.read_bytes() != payload:
            raise ValueError("Snapshot integrity failure")
    destination = Path("web/public/replay.json")
    destination.parent.mkdir(exist_ok=True, parents=True)
    destination.write_text(
        json.dumps(
            {"runs": public, "images": crops}, default=str, separators=(",", ":")
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=61)
    build(parser.parse_args().seed)
