"""Transactional operator sign-off. The model never receives these capabilities."""

import hashlib
import json
import secrets
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal, TypedDict
from uuid import uuid4

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from incidentiq.investigation.demo import snapshot_for
from incidentiq.investigation.evidence import Row, Snapshot
from incidentiq.investigation.policy import Report
from incidentiq.investigation.retrieval import ROOT
from incidentiq.storage.replay import DB, connect

from .recovery import batch, proposal, simulate

KEY = Path("artifacts/operator.key")
CACHE = Path("artifacts/vision/predictions.json")
SCHEMA = """
CREATE TABLE IF NOT EXISTS recovery_events (
 incident text NOT NULL, version integer NOT NULL, action_id text NOT NULL,
 actor text NOT NULL, event text NOT NULL, at timestamptz NOT NULL,
 proposal_hash text NOT NULL, body jsonb NOT NULL,
 PRIMARY KEY (incident,version), UNIQUE(action_id,event)
);
CREATE UNIQUE INDEX IF NOT EXISTS recovery_once ON recovery_events(action_id)
 WHERE event IN ('approved','declined','expired');
CREATE OR REPLACE FUNCTION forbid_recovery_edit() RETURNS trigger LANGUAGE plpgsql AS
$$ BEGIN RAISE EXCEPTION 'Recovery history is append-only'; END; $$;
CREATE OR REPLACE TRIGGER immutable_recovery_history BEFORE UPDATE OR DELETE ON recovery_events
 FOR EACH ROW EXECUTE FUNCTION forbid_recovery_edit();
"""


class Conflict(ValueError):
    pass


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    snapshot_hash: str = Field(pattern="^[0-9a-f]{64}$")


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    state_version: int = Field(gt=0)
    proposal_hash: str = Field(pattern="^[0-9a-f]{64}$")
    action_id: str = Field(pattern="^[0-9a-f]{32}$")
    decision: Literal["approve", "decline"]


class State(TypedDict, total=False):
    proposal: Row
    result: Row


def digest(data: Row) -> str:
    return hashlib.sha256(
        json.dumps(
            data, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def flow(db: DB, snap: Snapshot, cache: Row, approval: Row | None = None) -> Any:
    def controller(state: State) -> State:
        plan = state["proposal"]
        decision = interrupt(digest(plan))
        if decision != "approve":
            return {
                "result": {
                    "reason": decision,
                    "handoff": "Engineer review required. Proposal "
                    + ("declined" if decision == "decline" else "expired")
                    + ".",
                }
            }
        if (
            not approval
            or approval["event"] != "approved"
            or approval["actor"] != "operator"
            or approval["proposal_hash"] != digest(plan)
        ):
            raise Conflict("Missing matching operator approval")
        return {"result": simulate(snap, plan, batch(snap, cache))}

    graph = StateGraph(State)
    graph.add_node("controller", controller)
    graph.add_edge(START, "controller")
    graph.add_edge("controller", END)
    return graph.compile(checkpointer=PostgresSaver(db))


def source(run: str) -> tuple[Snapshot, Row, Row]:
    snap = snapshot_for(run)
    report = Report.model_validate(
        json.loads((ROOT / f"{run}.json").read_text())["graph"]["report"]
    )
    raw = CACHE.read_bytes()
    return (
        snap,
        proposal(snap, report, hashlib.sha256(raw).hexdigest()),
        json.loads(raw),
    )


def latest(db: DB, run: str) -> Row | None:
    return db.execute(
        "SELECT * FROM recovery_events WHERE incident=%s ORDER BY version DESC LIMIT 1",
        (run,),
    ).fetchone()


def append(
    db: DB, plan: Row, event: str, actor: str, now: datetime, version: int, body: Row
) -> None:
    db.execute(
        "INSERT INTO recovery_events VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            plan["report"]["incident_id"],
            version,
            plan["action_id"],
            actor,
            event,
            now,
            digest(plan),
            Jsonb(body),
        ),
    )


def transition(
    db: DB,
    run: str,
    request: Request | Review,
    *,
    now: datetime | None = None,
    load: Callable[[str], tuple[Snapshot, Row, Row]] = source,
) -> Row:
    # Serialize both first issuance and competing sign-offs in this transaction.
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("recovery:" + run,))
    last = latest(db, run)
    if last and last["event"] != "pending":
        raise Conflict("This action is already closed")
    if isinstance(request, Review) and (
        not last
        or (request.action_id, request.state_version, request.proposal_hash)
        != (last["action_id"], last["version"], last["proposal_hash"])
    ):
        raise Conflict("Stale or incorrect approval")
    snap, base, cache = load(run)
    if snap.run != run or base["report"]["incident_id"] != run:
        raise Conflict("Incorrect incident")
    if isinstance(request, Request) and request.snapshot_hash != snap.digest:
        raise Conflict("Refresh the evidence")
    if now is None:
        clock = db.execute("SELECT clock_timestamp() AS t").fetchone()
        assert clock is not None
        now = clock["t"]
    action_id = last["action_id"] if last else uuid4().hex
    config = {"configurable": {"thread_id": "recovery-" + action_id}}
    graph = flow(db, snap, cache)
    issued = last["at"] if last else now
    expires = issued + timedelta(minutes=5)
    plan = dict(base, action_id=action_id, state_version=1, expires=expires.isoformat())
    if last is None:
        graph.invoke({"proposal": plan}, config)
        append(db, plan, "pending", "operator", now, 1, plan)
    else:
        checkpoint = graph.get_state(config)
        if (
            digest(plan) != last["proposal_hash"]
            or last["body"] != plan
            or checkpoint.values.get("proposal") != plan
            or checkpoint.next != ("controller",)
            or not checkpoint.interrupts
            or checkpoint.interrupts[0].value != digest(plan)
        ):
            raise Conflict("Missing or changed proposal checkpoint")
    if now < issued:
        raise Conflict("Invalid clock")
    if now >= expires or isinstance(request, Review):
        decision = (
            "expired"
            if now >= expires
            else (
                "approve"
                if isinstance(request, Review) and request.decision == "approve"
                else "decline"
            )
        )
        event = {"approve": "approved", "decline": "declined", "expired": "expired"}[
            decision
        ]
        append(
            db,
            plan,
            event,
            "controller" if decision == "expired" else "operator",
            now,
            2,
            {"wait_seconds": (now - issued).total_seconds()},
        )
        # LangGraph persists writes on a background thread. Read the decision
        # before invoking it so only the saver uses the connection during resume.
        resumed = flow(db, snap, cache, latest(db, run))
        result = resumed.invoke(Command(resume=decision), config)["result"]
        result["wait_seconds"] = (now - issued).total_seconds()
        result["snapshot_hash"] = snap.digest
        version = 3
        if decision == "approve":
            append(
                db,
                plan,
                "applied",
                "controller",
                now,
                version,
                {"state": result["applied"]},
            )
            version += 1
            if result["rolled_back"]:
                append(
                    db,
                    plan,
                    "rolled_back",
                    "controller",
                    now,
                    version,
                    {"state": result["before"]},
                )
                version += 1
        append(
            db,
            plan,
            "resolved" if result.get("recovered") else "escalated",
            "controller",
            now,
            version,
            result,
        )
    current = latest(db, run)
    if not current:
        raise Conflict("Missing recovery state")
    return current


def setup() -> None:
    from incidentiq.storage.replay import connection_string

    with PostgresSaver.from_conn_string(connection_string()) as saver:
        saver.setup()
    with connect() as db:
        db.execute(SCHEMA)
    if not KEY.exists():
        with KEY.open("x") as handle:
            KEY.chmod(0o600)
            handle.write(secrets.token_urlsafe(32))
    print("Recovery enabled. Local operator key stored in", KEY)


if __name__ == "__main__":
    setup()
