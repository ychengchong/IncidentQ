"""Run paired continuation trials with simulated sign-off in a discarded transaction."""

import hashlib
import json
from datetime import timedelta

from incidentiq.investigation.evidence import TOOLS, Row, Snapshot, freeze
from incidentiq.investigation.policy import make_report, supported
from incidentiq.observability.capture import records
from incidentiq.policy.controller import CACHE, Request, Review, transition
from incidentiq.policy.recovery import proposal
from incidentiq.simulator.shifts import MODES, generate
from incidentiq.storage.replay import connect


def main() -> None:
    raw = CACHE.read_bytes()
    cache = json.loads(raw)
    results: list[Row] = []
    with connect() as db, db.transaction(force_rollback=True):
        db.execute(
            "CREATE TEMP TABLE recovery_events (LIKE public.recovery_events INCLUDING ALL) ON COMMIT DROP"
        )
        for i, mode in enumerate(MODES * 10):
            images, shifts, labels = generate(cache, 6000 + i, experiment=mode)
            shift = shifts[0]
            run = shift["id"]
            cutoff = shift["start"] + timedelta(seconds=labels[0]["onset"] + 60)
            signals = [dict(s, run_id=run) for s in records(shift)]
            snap = freeze(run, shift["rows"], cutoff, images, signals)
            cause = supported({k: snap.get(k) for k in TOOLS})
            report = make_report(snap, cause, [snap.ref(k) for k in TOOLS])
            result: Row = {
                "run": run,
                "mode": mode,
                "cause": cause,
                "acted": bool(report.proposed_action),
            }
            if report.proposed_action:
                plan = proposal(snap, report, hashlib.sha256(raw).hexdigest())

                def load(
                    _: str, s: Snapshot = snap, p: Row = plan
                ) -> tuple[Snapshot, Row, Row]:
                    return s, p, cache

                pending = transition(
                    db, run, Request(snapshot_hash=snap.digest), now=cutoff, load=load
                )
                review = Review(
                    state_version=1,
                    proposal_hash=pending["proposal_hash"],
                    action_id=pending["action_id"],
                    decision="approve",
                )
                outcome = transition(db, run, review, now=cutoff, load=load)
                result.update(outcome["body"])
            results.append(result)
    path = CACHE.parents[1] / "recovery.json"
    path.write_text(json.dumps(results, indent=2))
    for mode in MODES:
        group = [r for r in results if r["mode"] == mode]
        print(
            mode,
            len(group),
            "actions",
            sum(r["acted"] for r in group),
            "resolved",
            sum(bool(r.get("recovered")) for r in group),
            "healthy controls",
            sum(all(w["healthy"] for w in r["control"]) for r in group if r["acted"]),
        )


if __name__ == "__main__":
    main()
