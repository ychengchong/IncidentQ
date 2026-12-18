import asyncio
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("langgraph.graph")
pytest.importorskip("mcp")
pytest.importorskip("sklearn")
from langgraph.checkpoint.memory import InMemorySaver
from mcp.shared.memory import create_connected_server_and_client_session

from incidentiq.investigation import evidence
from incidentiq.investigation.evidence import TOOLS, Row, Snapshot, freeze, server
from incidentiq.investigation.graph import graph, investigate
from incidentiq.investigation.model import Budget, Recorded
from incidentiq.investigation.policy import make_report, validate


def fixture(missing: bool = False, conflict: bool = False) -> Snapshot:
    end = datetime(2026, 1, 1, tzinfo=UTC)
    rows: list[Row] = [
        {
            "run_id": "R",
            "ts": end - timedelta(seconds=i),
            "trace_id": str(i),
            "route": "pass",
            "backlog": 0,
            "status": "ok",
            "score": 0.9,
            "threshold": 0.5,
            "config": "v1",
            "sharpness": 1.0,
            "reference_sharpness": 1.0,
            "crop": "x",
            "reference": "x",
            "latency_ms": 20,
        }
        for i in range(1, 181)
    ]
    if conflict:
        rows[0].update(config="v2", threshold=0.99, sharpness=0.1, route="review")
    rows.extend(
        [
            dict(rows[0], ts=end, config="future"),
            dict(rows[0], run_id="other", config="private"),
        ]
    )
    ns = int((end.timestamp() - 60) * 1e9)
    signal = {
        "kind": "request",
        "run_id": "R",
        "trace_id": "60",
        "log": {"event": "ok", "message": "private"},
        "span": {
            "trace": "a",
            "span": "b",
            "start_ns": ns - 20000000,
            "end_ns": ns,
            "status": "UNSET",
            "attributes": {"request.id": "60"},
        },
    }
    return freeze("R", rows, end, {"x": "jpeg"}, [] if missing else [signal])


def test_scope_and_claims() -> None:
    snap = fixture()
    assert "private" not in snap.payload and "future" not in snap.payload
    refs = [snap.ref(k) for k in TOOLS]
    report = make_report(snap, "healthy", refs)
    validate(snap, report)
    for key, value in [
        ("finding", "unsupported"),
        ("proposed_action", "write"),
        ("runbook_id", "other"),
        ("incident_id", "other"),
    ]:
        with pytest.raises(ValueError):
            validate(snap, report.model_copy(update={key: value}))
    for other in (
        Snapshot("X", snap.cutoff, snap.payload),
        Snapshot("R", snap.cutoff + timedelta(seconds=1), snap.payload),
    ):
        with pytest.raises(ValueError):
            other.resolve(refs[0])
    for bad in (fixture(missing=True), fixture(conflict=True)):
        with pytest.raises(ValueError):
            make_report(bad, "healthy", [bad.ref(k) for k in TOOLS])


async def decide(prompt: str, choices: str, remaining: int) -> tuple[str, int, int]:
    return ("C" if choices == "ITC" else "A", 10, 1)


def test_protocol_and_resume(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        evidence,
        "search",
        lambda topic, *args: [{"id": topic + "_v1", "text": "guide"}],
    )

    async def run() -> None:
        snap = fixture()
        saver = InMemorySaver()
        config = {"configurable": {"thread_id": "demo"}}
        async with create_connected_server_and_client_session(server(snap)) as client:
            tools = await client.list_tools()
            assert {t.name for t in tools.tools} == {
                *TOOLS,
                "search_runbooks",
                "find_prior_incidents",
            }
            assert (
                await client.call_tool("search_runbooks", {"topic": "invalid"})
            ).isError
            flow = graph(snap, client, Budget(decide), saver)
            first = await flow.ainvoke(
                {"incident_id": snap.run, "snapshot_hash": snap.digest}, config
            )
            assert "report" not in first and len(first["tools"]) == 5
            resumed = graph(snap, client, Budget(decide), saver)
            final = await resumed.ainvoke(None, config)
            assert final["termination"] == "closed"
            assert len(final["tools"]) == 7 and final["remaining"]["tokens"] == 11970
            assert final["tools"][1] == TOOLS[3]
        for bad in (fixture(missing=True), fixture(conflict=True)):
            result = await investigate(bad, "graph", decide)
            assert result["failure"] is None and len(result["calls"]) == 4
            assert result["report"]["status"] == "escalated"
            assert result["report"]["proposed_action"] is None
        failed = await investigate(snap, "graph", Recorded([]))
        assert failed["failure"] and failed["report"]["status"] == "escalated"

    asyncio.run(run())


def test_budget_and_ordered_replay() -> None:
    async def run() -> None:
        budget = Budget(decide)
        await budget.choose("judge", "same")
        calls = budget.calls + [dict(budget.calls[0], choice="B")]
        replay = Budget(Recorded(calls))
        assert await replay.choose("judge", "same") == "A"
        assert await replay.choose("judge", "same") == "B"
        with pytest.raises(ValueError):
            await Budget(Recorded(calls)).choose("judge", "changed")
        for _ in range(8):
            budget.tool("read")
        with pytest.raises(ValueError):
            budget.tool("read")
        for _ in range(3):
            await budget.choose("judge", "same")
        with pytest.raises(ValueError):
            await budget.choose("judge", "same")
        with pytest.raises(ValueError):
            await Budget(decide, tokens=11999).choose("judge", "same")

    asyncio.run(run())
