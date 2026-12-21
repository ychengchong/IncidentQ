"""Build sealed, read-only operator reports for the four local demo shifts."""

import argparse
import asyncio
import json
import logging
import sys
from datetime import timedelta
from pathlib import Path

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from incidentiq.storage.replay import connect, connection_string

from .evidence import Row, Snapshot, freeze
from .graph import METHODS, investigate
from .model import Local, Recorded
from .retrieval import ROOT


def snapshot_for(run_id: str) -> Snapshot:
    with connect() as db:
        shift = db.execute("SELECT * FROM shifts WHERE id=%s", (run_id,)).fetchone()
        if not shift:
            raise ValueError("Unknown shift")
        cutoff = min(shift["cutoff"], shift["start_at"] + timedelta(seconds=210))
        rows = list(
            db.execute(
                "SELECT * FROM visible_inspections WHERE run_id=%s AND ts >= %s AND ts < %s ORDER BY ts",
                (run_id, cutoff - timedelta(seconds=180), cutoff),
            )
        )
        refs = {row[k] for row in rows for k in ("reference", "crop")}
        images = {
            r["ref"]: r["jpeg"]
            for r in db.execute(
                "SELECT ref,jpeg FROM crops WHERE ref=ANY(%s)", (list(refs),)
            )
        }
        telemetry = db.execute(
            "SELECT signals FROM telemetry_snapshots WHERE run_id=%s", (run_id,)
        ).fetchone()
        if not telemetry:
            raise ValueError("Missing telemetry")
        signals = [{**r, "run_id": run_id} for r in telemetry["signals"]]
        return freeze(run_id, rows, cutoff, images, signals)


async def build(record: bool, seed: int, *, tapes: Row | None = None) -> None:
    logging.disable(logging.INFO)
    results: dict[str, Row] = {}
    benchmark = ROOT / "benchmark.json"
    scores = json.loads(benchmark.read_text())["summary"] if benchmark.exists() else {}
    if not scores and tapes is not None:
        scores = json.loads(Path("fixtures/recordings.json").read_text())["scores"]
    async with AsyncPostgresSaver.from_conn_string(connection_string()) as saver:
        await saver.setup()
        for i in range(1, 5):
            snap = snapshot_for(f"R{seed}{i}")
            methods = {}
            tape = ROOT / f"{snap.run}.json"
            bootstrap = tapes is not None and not tape.exists()
            original = (
                tapes[snap.run]
                if tapes is not None and bootstrap
                else ({} if record else json.loads(tape.read_text()))
            )
            for name in METHODS:
                engine = Local() if record else Recorded(original[name]["calls"])
                outcome = await investigate(snap, name, engine, saver)
                if (
                    not record
                    and not bootstrap
                    and any(
                        outcome[k] != original[name][k]
                        for k in ("report", "calls", "tools")
                    )
                ):
                    raise ValueError("Report mismatch")
                if outcome["failure"]:
                    raise RuntimeError(f"{name} failed: {outcome['failure']}")
                if bootstrap:
                    if (
                        outcome["calls"] != original[name]["calls"]
                        or outcome["report"]["cause"] != original[name]["cause"]
                    ):
                        raise ValueError("Seed investigation diverged")
                    outcome["ms"] = original[name]["ms"]
                methods[name] = outcome if record or bootstrap else original[name]
            report = methods["graph"]["report"]
            results[snap.run] = {
                "report": report,
                "evidence": [snap.resolve(ref) for ref in report["evidence_ids"]],
                "comparison": [
                    {
                        "name": name,
                        "cause": m["report"]["cause"],
                        "ms": m["ms"],
                        "tokens": m["tokens"],
                        "usd": m["usd"],
                        "correct": scores.get(name, {}).get("correct"),
                        "faults": scores.get(name, {}).get("faults"),
                    }
                    for name, m in methods.items()
                ],
            }
            print(
                snap.run, report["cause"], report["status"], methods["graph"]["thread"]
            )
            if record or bootstrap:
                tape.write_text(json.dumps(methods))
    Path("web/public/investigations.json").write_text(
        json.dumps({"mode": "recorded", "runs": results})
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--seed", type=int, default=61)
    args = parser.parse_args()
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(build(args.record, args.seed))
