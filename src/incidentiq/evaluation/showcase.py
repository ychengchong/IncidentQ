"""Refresh just the measured data block of the single-file static demo."""

import hashlib
import json
import re
from pathlib import Path

from incidentiq.investigation.demo import snapshot_for
from incidentiq.investigation.policy import Report
from incidentiq.policy.controller import CACHE, ROOT
from incidentiq.policy.recovery import batch, proposal, simulate
from incidentiq.storage.replay import Row, connect, read_run


def capture(run: str) -> Row:
    snap = snapshot_for(run)
    methods = json.loads((ROOT / f"{run}.json").read_text())
    report = Report.model_validate(methods["rules"]["report"])
    with connect() as db:
        shift = read_run(db, run)
        if not shift or report.snapshot_hash != snap.digest:
            raise ValueError("Missing or stale demo")
        windows = shift["windows"][:21]
        recent = [r for w in windows[-6:] for r in w["records"]]
        sample = next((r for r in recent if r["route"] == "review"), recent[0])
        pair = []
        for name in ("reference", "crop"):
            row = db.execute(
                "SELECT jpeg FROM crops WHERE ref=%s", (sample[name],)
            ).fetchone()
            assert row
            pair.append(row["jpeg"])
    item: Row = {
        "run": run,
        "alerts": shift["alerts"],
        "reviews": [w["reviews"] for w in windows],
        "pair": pair,
        "trace": sample["trace_id"],
        "score": sample["score"],
        "cutoff": sample["threshold"],
        "ms": sample["latency_ms"],
        "finding": re.sub(r"0\.\d{5,}", lambda m: f"{float(m[0]):.2%}", report.finding),
        "alternative": report.alternative_checked,
        "action": report.proposed_action,
        "graph": methods["graph"]["report"]["status"],
    }
    if report.proposed_action:
        raw = CACHE.read_bytes()
        plan = proposal(snap, report, hashlib.sha256(raw).hexdigest())
        outcome = simulate(snap, plan, batch(snap, json.loads(raw)))
        item.update({k: outcome[k] for k in ("control", "treated", "recovered")})
    return item


def main() -> None:
    data = json.dumps(
        [capture(f"R61{i}") for i in range(1, 5)], separators=(",", ":")
    ).replace("<", "\\u003c")
    path = Path("demo/index.html")
    before, rest = path.read_text(encoding="utf8").split(
        '<script id="data" type="application/json">'
    )
    _, after = rest.split("</script>", 1)
    temp = path.with_suffix(".tmp")
    temp.write_text(
        before
        + '<script id="data" type="application/json">'
        + data
        + "</script>"
        + after,
        encoding="utf8",
        newline="\n",
    )
    temp.replace(path)


if __name__ == "__main__":
    main()
