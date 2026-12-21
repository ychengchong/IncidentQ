"""LangGraph investigator, independent reviewer, and deterministic release gate."""

import asyncio
import json
import time
import uuid
from typing import Any, TypedDict

import httpx
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from mcp import ClientSession
from mcp.shared.memory import create_connected_server_and_client_session

from .evidence import TOOLS, Row, Snapshot, server
from .model import OPTIONS, Budget, Decision
from .policy import (
    ACTIONS,
    CAUSES,
    Cause,
    Report,
    facts,
    make_report,
    supported,
    validate,
)
from .retrieval import search

METHODS = ("rules", "summary", "rag", "graph")


class State(TypedDict, total=False):
    incident_id: str
    snapshot_hash: str
    version: int
    refs: list[str]
    hypothesis: Cause
    remaining: dict[str, float]
    pending_action: str | None
    termination: str
    report: Row
    attempt: int
    reviewer_vote: Cause
    calls: list[Row]
    tools: list[str]


def describe(data: dict[str, Row]) -> str:
    f = facts(data)
    facts_text = [
        "All measurements available" if f["complete"] else "Incomplete measurements",
        f"{f['requests']} requests",
        f"{f['reviews']} manual reviews"
        if f["reviews"]
        else "all requests passed automatically",
        f"{f['sharpness_loss_count']} images lost sharpness"
        if f["sharpness_loss_count"]
        else "images stayed sharp",
        f"threshold increased, same scores caused {f['new_reviews']} reviews instead of {f['old_reviews']}"
        if f["old_cutoff"] != f["current_cutoff"]
        else "settings unchanged",
        f"{f['timeouts']} requests exceeded the timeout deadline"
        if f["timeouts"]
        else "all responses on time",
    ]
    return (
        "Examples:\nAll passed automatically, stable signals = A\nImages lost sharpness = B\nThreshold increased = C\nTimeout deadline exceeded = D\nIncomplete measurements = E\nCurrent observations: "
        + ", ".join(facts_text)
        + "."
    )


def passage(rows: list[Row]) -> str:
    return json.dumps([r["text"] for r in rows], ensure_ascii=True)[:1700]


def cause(answer: str) -> Cause:
    return CAUSES["ABCDE".index(answer)]


def graph(
    snapshot: Snapshot,
    client: ClientSession,
    budget: Budget,
    saver: Any,
    review: bool = True,
    blind_review: bool = False,
) -> Any:
    start = time.monotonic()

    def check(state: State) -> None:
        nonlocal start
        if (
            state["incident_id"] != snapshot.run
            or state["snapshot_hash"] != snapshot.digest
        ):
            raise ValueError("Checkpoint scope mismatch")
        if state.get("calls") and not budget.calls:
            start -= 30 - state["remaining"]["seconds"]
            budget.calls.extend(state["calls"])
            budget.tools.extend(state["tools"])
            budget.tokens = 12000 - int(state["remaining"]["tokens"])
        if time.monotonic() - start >= 30:
            raise TimeoutError("Investigation deadline exceeded")

    def usage() -> State:
        return {
            "calls": list(budget.calls),
            "tools": list(budget.tools),
            "remaining": {
                "tools": 8 - len(budget.tools),
                "requests": 4 - len(budget.calls),
                "tokens": 12000 - budget.tokens,
                "seconds": max(0, 30 - (time.monotonic() - start)),
            },
        }

    async def tool(name: str, **kwargs: str) -> Row:
        budget.tool(name)
        from incidentiq.observability.service import tools, tracer

        started = time.perf_counter()
        result_code = "error"
        try:
            with tracer.start_as_current_span("mcp." + name, record_exception=False):
                record = await invoke(name, kwargs)
            result_code = "ok"
            return record
        finally:
            tools.labels(name, result_code).observe(time.perf_counter() - started)

    async def invoke(name: str, kwargs: dict[str, str]) -> Row:
        result = await client.call_tool(name, kwargs)
        if result.isError or result.structuredContent is None:
            raise ValueError("Invalid MCP result")
        record = result.structuredContent
        if name in TOOLS and record != snapshot.get(name):
            raise ValueError("Unverified MCP evidence")
        return record

    def data(state: State) -> dict[str, Row]:
        check(state)
        return {ref.split("-", 1)[1]: snapshot.resolve(ref) for ref in state["refs"]}

    async def collect(state: State) -> State:
        check(state)
        metrics = await tool(TOOLS[0])
        windows = metrics["windows"][-6:]
        plan = await budget.choose(
            "plan",
            f"Choose the first evidence tool. Recent window counts: {json.dumps(windows)}. I image samples, T trace, C config. Reply I, T or C.",
            "ITC",
        )
        first = TOOLS["ITC".index(plan) + 1]
        refs = [metrics["id"]]
        for name in dict.fromkeys([first, *TOOLS[1:]]):
            refs.append((await tool(name))["id"])
        return {**usage(), "refs": refs, "version": 1}

    async def investigate(state: State) -> State:
        records = data(state)
        retry = state.get("attempt", 0) > 0
        hint = (
            f"Recheck against reviewer vote {state.get('reviewer_vote')}. "
            if retry
            else ""
        )
        lead = state["refs"][1].split("-", 1)[1]
        answer = await budget.choose(
            "retry" if retry else "investigator",
            f"{hint}First check {lead}. {describe(records)} Choose the cause. {OPTIONS}",
        )
        return {
            **usage(),
            "hypothesis": cause(answer),
            "attempt": 2 if retry else 1,
            "version": state["version"] + 1,
        }

    async def critique(state: State) -> State:
        records = data(state)
        proposed = state["hypothesis"]
        guides = (await tool("search_runbooks", topic=proposed))["matches"]
        prior = (await tool("find_prior_incidents", topic=proposed))["matches"]
        answer = await budget.choose(
            "reviewer",
            f"Independently classify this station. {describe(records)} Choose the cause. {OPTIONS}"
            if blind_review
            else f"Runbook data {passage(guides[:1])}. Training example {passage(prior[:1])}. Verify proposal {proposed} and action {ACTIONS[proposed]}. Check for contradictions. {describe(records)} Choose the independently supported diagnosis. {OPTIONS}",
        )
        return {
            **usage(),
            "reviewer_vote": cause(answer)
            if guides and guides[0]["id"] == proposed + "_v1"
            else "unknown",
            "version": state["version"] + 1,
        }

    async def gate(state: State) -> State:
        records = data(state)
        valid = state["hypothesis"] == supported(records) and (
            not review or state["hypothesis"] == state.get("reviewer_vote")
        )
        if valid and review and state["attempt"] == 2:
            guides = (await tool("search_runbooks", topic=state["hypothesis"]))[
                "matches"
            ]
            valid = bool(guides) and guides[0]["id"] == state["hypothesis"] + "_v1"
        if not valid and state["attempt"] == 1:
            return {"termination": "retry"}
        result = make_report(
            snapshot, state["hypothesis"] if valid else "unknown", state["refs"]
        )
        validate(snapshot, result)
        return {
            **usage(),
            "report": result.model_dump(mode="json"),
            "termination": result.status,
            "pending_action": result.proposed_action,
            "version": state["version"] + 1,
        }

    g = StateGraph(State)
    g.add_node("collect", collect)
    g.add_node("investigate", investigate)
    g.add_node("gate", gate)
    g.add_edge(START, "collect")
    g.add_edge("collect", "investigate")
    if review:
        g.add_node("critique", critique)
        g.add_conditional_edges(
            "investigate", lambda s: "critique" if s["attempt"] == 1 else "gate"
        )
        g.add_edge("critique", "gate")
    else:
        g.add_edge("investigate", "gate")
    g.add_conditional_edges(
        "gate", lambda s: "investigate" if s["termination"] == "retry" else END
    )
    return g.compile(checkpointer=saver, interrupt_after=["collect"])


async def investigate(
    snapshot: Snapshot,
    method: str,
    model: Decision,
    saver: Any = None,
    *,
    blind_review: bool = False,
) -> Row:
    if method not in (*METHODS, "solo"):
        raise ValueError("Unknown method")
    start = time.perf_counter()
    budget = Budget(model)
    failure = None
    thread = uuid.uuid4().hex
    report: Report
    try:
        async with asyncio.timeout(30):
            if method in ("graph", "solo"):
                async with create_connected_server_and_client_session(
                    server(snapshot)
                ) as client:
                    flow = graph(
                        snapshot,
                        client,
                        budget,
                        saver or InMemorySaver(),
                        method == "graph",
                        blind_review,
                    )
                    config = {"configurable": {"thread_id": thread}}
                    await flow.ainvoke(
                        {"incident_id": snapshot.run, "snapshot_hash": snapshot.digest},
                        config,
                    )
                    final = await flow.ainvoke(None, config)
                    report = Report.model_validate(final["report"])
            else:
                data = {name: snapshot.get(name) for name in TOOLS}
                candidate = supported(data)
                if method != "rules":
                    extra = ""
                    if method == "rag":
                        budget.tool("search_runbooks")
                        extra = "Runbook data " + passage(search("general")) + " "
                    answer = await budget.choose(
                        method, extra + describe(data) + " Choose the cause. " + OPTIONS
                    )
                    candidate = (
                        cause(answer) if cause(answer) == candidate else "unknown"
                    )
                report = make_report(
                    snapshot, candidate, [r["id"] for r in data.values()]
                )
            validate(snapshot, report)
    except (TimeoutError, ValueError, OSError, ExceptionGroup, httpx.HTTPError) as exc:
        failure = type(exc).__name__
        report = make_report(snapshot, "unknown", [])
    return {
        "method": method,
        "thread": thread,
        "report": report.model_dump(mode="json"),
        "failure": failure,
        "calls": budget.calls,
        "tools": budget.tools,
        "tokens": budget.tokens,
        "usd": 0,
        "ms": round((time.perf_counter() - start) * 1000, 2),
    }
