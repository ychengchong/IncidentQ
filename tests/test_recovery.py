import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

import pytest

pytest.importorskip("mcp")
pytest.importorskip("langgraph.checkpoint.postgres")
pytest.importorskip("fastapi")
pytest.importorskip("torchvision")

from fastapi.testclient import TestClient

from incidentiq.api import reviews
from incidentiq.api.app import app
from incidentiq.policy import controller as ctl
from incidentiq.policy.recovery import batch, simulate
from incidentiq.storage.replay import DB, connect


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    key = tmp_path / "test.key"
    key.write_text("x" * 40)
    monkeypatch.setattr(reviews, "KEY", key)
    with TestClient(app) as test:
        yield test


def test_auth_and_ambiguous_decisions(client: TestClient) -> None:
    url = "/v1/incidents/R612/reviews"
    body = {
        "state_version": 1,
        "action_id": "a" * 32,
        "proposal_hash": "1" * 64,
        "decision": "approve",
    }
    for role in ("viewer", "investigator", "controller", ""):
        assert (
            client.post(
                url, json=body, headers={"Authorization": "Bearer " + role}
            ).status_code
            == 403
        )
    for change in (
        {"parameters": {"worker": "other"}},
        {"decision": "execute"},
        {"state_version": True},
        {"actor": "operator"},
    ):
        assert client.post(url, json=body | change).status_code == 422
    assert (
        client.post(
            url,
            content='{"decision":"approve","decision":"decline"}',
            headers={"Content-Type": "application/json"},
        ).status_code
        == 422
    )


@pytest.fixture
def db() -> Iterator[DB]:
    if os.getenv("INCIDENTIQ_TEST_DB") != "1" or not (ctl.ROOT / "R612.json").exists():
        pytest.skip("Requires local seed 61 investigation and PostgreSQL")
    with connect() as conn, conn.transaction(force_rollback=True):
        conn.execute("SET LOCAL lock_timeout = '5s'")
        conn.execute(
            "CREATE TEMP TABLE recovery_events (LIKE public.recovery_events INCLUDING ALL) ON COMMIT DROP"
        )
        yield conn


def test_http_resume_and_conflicts(
    db: DB, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    @contextmanager
    def session() -> Iterator[DB]:
        yield db

    monkeypatch.setattr(reviews, "connect", session)
    client.headers["Authorization"] = "Bearer " + "x" * 40
    url = "/v1/incidents/R612/"
    snap, plan, cache = ctl.source("R612")
    assert (
        client.post(url + "proposals", json={"snapshot_hash": "0" * 64}).status_code
        == 409
    )
    assert ctl.latest(db, "R612") is None
    req = {"snapshot_hash": snap.digest}
    pending = client.post(url + "proposals", json=req).json()
    assert pending == client.post(url + "proposals", json=req).json()
    msg = {
        "state_version": pending["version"],
        "proposal_hash": pending["proposal_hash"],
        "action_id": pending["action_id"],
        "decision": "approve",
    }
    for change in (
        {"state_version": 2},
        {"proposal_hash": "0" * 64},
        {"action_id": "0" * 32},
    ):
        assert client.post(url + "reviews", json=msg | change).status_code == 409
    assert client.post("/v1/incidents/R614/reviews", json=msg).status_code == 409
    with monkeypatch.context() as patch:
        patch.setattr(ctl.PostgresSaver, "get_tuple", lambda *args: None)
        assert client.post(url + "reviews", json=msg).status_code == 409
    altered = plan | {"parameters": {"threshold": 0}}
    with pytest.raises(ctl.Conflict):
        ctl.transition(
            db,
            snap.run,
            ctl.Review.model_validate(msg),
            load=lambda run: (snap, altered, cache),
        )
    with pytest.raises(ValueError):
        simulate(snap, altered, batch(snap, cache))
    assert client.get(url + "recovery").json() == pending
    result = client.post(url + "reviews", json=msg).json()
    assert result["event"] == "resolved" and len(result["body"]["treated"]) == 3
    assert client.post(url + "reviews", json=msg).status_code == 409
    assert client.get(url + "recovery").json() == result
    assert events(db) == ["pending", "approved", "applied", "resolved"]


def events(db: DB) -> list[str]:
    return [
        r["event"]
        for r in db.execute("SELECT event FROM recovery_events ORDER BY version")
    ]


@pytest.mark.parametrize("case", ["decline", "expire", "failure"])
def test_safe_exit(db: DB, case: str, monkeypatch: pytest.MonkeyPatch) -> None:
    snap, _plan, cache = ctl.source("R614")
    pending = ctl.transition(
        db, snap.run, ctl.Request(snapshot_hash=snap.digest), now=snap.cutoff
    )
    review = ctl.Review(
        action_id=pending["action_id"],
        proposal_hash=pending["proposal_hash"],
        state_version=1,
        decision="decline" if case == "decline" else "approve",
    )
    if case == "failure":
        monkeypatch.setattr(ctl, "batch", lambda *_: batch(snap, cache)[:49])
    end = ctl.transition(
        db,
        snap.run,
        review,
        now=snap.cutoff + timedelta(seconds=300 if case == "expire" else 2),
    )
    assert end["event"] == "escalated" and end["body"]["handoff"]
    if case == "failure":
        assert events(db) == [
            "pending",
            "approved",
            "applied",
            "rolled_back",
            "escalated",
        ]
        assert end["body"]["final"] == end["body"]["before"]
        assert not end["body"]["treated"][2]["healthy"]
    else:
        assert events(db) == [
            "pending",
            "expired" if case == "expire" else "declined",
            "escalated",
        ]


def test_no_override(db: DB) -> None:
    for run in ("R611", "R613"):
        with pytest.raises(ValueError):
            ctl.source(run)
    assert not events(db)


def test_expiry_sweep(db: DB, monkeypatch: pytest.MonkeyPatch) -> None:
    @contextmanager
    def session() -> Iterator[DB]:
        yield db

    monkeypatch.setattr(reviews, "connect", session)
    monkeypatch.setattr(reviews, "KEY", ctl.CACHE)
    snap, _, _ = ctl.source("R612")
    ctl.transition(
        db, snap.run, ctl.Request(snapshot_hash=snap.digest), now=snap.cutoff
    )
    reviews.expire_pending()
    reviews.expire_pending()
    assert events(db) == ["pending", "expired", "escalated"]


@pytest.mark.parametrize("run", ["R612", "R613", "R614"])
def test_matched_playbooks(db: DB, run: str) -> None:
    import json

    from incidentiq.investigation.policy import Report
    from incidentiq.policy.recovery import proposal

    snap = ctl.snapshot_for(run)
    report = Report.model_validate(
        json.loads((ctl.ROOT / f"{run}.json").read_text())["rules"]["report"]
    )
    plan = proposal(snap, report, "fixture")
    traffic = batch(snap, json.loads(ctl.CACHE.read_text()))
    result = simulate(snap, plan, traffic)
    assert result["recovered"] and all(w["healthy"] for w in result["treated"])
    assert not all(w["healthy"] for w in result["control"])
    assert result["treated"][0]["start"] == snap.cutoff.isoformat()
    assert result["simulated_seconds"] == 30
