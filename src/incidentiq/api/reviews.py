"""Authenticated local sandbox endpoints. No credentials in the replay bundle."""

import asyncio
import json
import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Response
from opentelemetry.trace import get_current_span
from psycopg import Error as DatabaseError
from starlette.requests import Request as HttpRequest

from incidentiq.investigation.demo import snapshot_for
from incidentiq.investigation.graph import investigate
from incidentiq.investigation.model import Recorded
from incidentiq.investigation.retrieval import ROOT
from incidentiq.observability.service import diagnoses, tracer
from incidentiq.policy.controller import KEY, Request, Review, latest, transition
from incidentiq.storage.replay import Row, connect

logger = logging.getLogger(__name__)


def expire_pending() -> None:
    if not KEY.is_file():
        return
    with connect() as db:
        rows = list(
            db.execute("""SELECT incident, body FROM recovery_events p
            WHERE event='pending' AND at + interval '5 minutes' <= clock_timestamp()
            AND NOT EXISTS(SELECT FROM recovery_events d WHERE d.action_id=p.action_id
                AND d.version>p.version)""")
        )
    for row in rows:
        try:
            with connect() as db:
                transition(
                    db,
                    row["incident"],
                    Request(snapshot_hash=row["body"]["report"]["snapshot_hash"]),
                )
        except (ValueError, KeyError, OSError, DatabaseError):
            logger.warning("Could not retire expired proposal for %s", row["incident"])


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    async def sweep() -> None:
        while True:
            await asyncio.sleep(10)
            try:
                await asyncio.to_thread(expire_pending)
            except (OSError, DatabaseError):
                logger.warning("Recovery database unavailable")

    async with asyncio.TaskGroup() as tasks:
        worker = tasks.create_task(sweep())
        try:
            yield
        finally:
            worker.cancel()


router = APIRouter(prefix="/v1/incidents/{run_id}", lifespan=lifespan)
HeaderValue = Annotated[str | None, Header()]


async def unambiguous(request: HttpRequest) -> None:
    def check(pairs: list[tuple[str, object]]) -> dict[str, object]:
        if len(dict(pairs)) != len(pairs):
            raise HTTPException(422, "Duplicate field")
        return dict(pairs)

    if len(request.headers.getlist("authorization")) > 1:
        raise HTTPException(403, "Ambiguous credentials")
    try:
        json.loads(await request.body() or b"{}", object_pairs_hook=check)
    except ValueError as exc:
        raise HTTPException(422, "Expected a JSON object") from exc


def operate(
    run_id: str,
    request: Request | Review,
    authorization: str | None,
    response: Response,
) -> Row:
    if not KEY.is_file():
        raise HTTPException(503, "Operator access is disabled")
    token = KEY.read_text().strip()
    if len(token) < 32 or not secrets.compare_digest(
        (authorization or "").encode(), ("Bearer " + token).encode()
    ):
        raise HTTPException(403, "Operator key required")
    if (
        not run_id.isascii()
        or not run_id.startswith("R")
        or not run_id[1:].isdigit()
        or len(run_id) > 20
    ):
        raise HTTPException(404, "Unknown shift")
    try:
        with connect() as db:
            result = transition(db, run_id, request)
    except (ValueError, OSError, KeyError) as exc:
        raise HTTPException(
            409, "Unavailable, changed or closed proposal. Refresh the report."
        ) from exc
    tracer_span = get_current_span()
    tracer_span.set_attribute("recovery.event", result["event"])
    if result["body"].get("reason") == "expired":
        response.status_code = 409
    return result


@router.post("/investigations")
async def investigate_recording(run_id: str) -> Row:
    """Read-only verification. No model endpoint and no write credentials."""
    if run_id not in {"R611", "R612", "R613", "R614"}:
        raise HTTPException(404, "Unknown recording")
    try:
        snap = await asyncio.to_thread(snapshot_for, run_id)
        original = json.loads((ROOT / f"{run_id}.json").read_text())["graph"]
    except (ValueError, OSError, KeyError) as exc:
        raise HTTPException(409, "Missing investigation evidence") from exc
    with tracer.start_as_current_span(
        "investigation.replay", record_exception=False
    ) as span:
        span.set_attribute("incident.id", run_id)
        outcome = await investigate(snap, "graph", Recorded(original["calls"]))
        report = outcome["report"]
        if (
            outcome["failure"]
            or report != original["report"]
            or outcome["calls"] != original["calls"]
        ):
            diagnoses.labels("unknown", "failed").observe(outcome["ms"] / 1000)
            raise HTTPException(409, "Evidence or recording mismatch")
        diagnoses.labels(report["cause"], report["status"]).observe(
            outcome["ms"] / 1000
        )
        span.set_attribute("diagnosis", report["cause"])
        span.set_attribute("recording.input_tokens", outcome["tokens"])
        span.set_attribute("recording.cost_usd", outcome["usd"])
        return {"mode": "recorded", "report": report, "tools": outcome["tools"]}


@router.get("/recovery")
def status(run_id: str) -> Row:
    if not KEY.is_file():
        return {"event": "disabled"}
    with connect() as db:
        return latest(db, run_id) or {"event": "available"}


@router.post("/proposals", dependencies=[Depends(unambiguous)])
def open_proposal(
    run_id: str, request: Request, response: Response, authorization: HeaderValue = None
) -> Row:
    return operate(run_id, request, authorization, response)


@router.post("/reviews", dependencies=[Depends(unambiguous)])
def review(
    run_id: str, request: Review, response: Response, authorization: HeaderValue = None
) -> Row:
    return operate(run_id, request, authorization, response)
