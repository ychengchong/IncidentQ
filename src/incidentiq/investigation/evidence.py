"""Create one sealed view before an investigator or MCP client exists."""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from statistics import median
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP

from .retrieval import search

Row = dict[str, Any]
Topic = Literal["blur", "threshold", "timeout", "healthy", "unknown", "general"]
TOOLS = (
    "get_station_metrics",
    "compare_image_samples",
    "trace_inspection",
    "get_config_history",
    "simulate_threshold",
)


@dataclass(frozen=True)
class Snapshot:
    run: str
    cutoff: datetime
    payload: str

    @property
    def digest(self) -> str:
        return hashlib.sha256(
            (self.run + self.cutoff.isoformat() + self.payload).encode()
        ).hexdigest()

    def ref(self, kind: str) -> str:
        return f"{self.digest[:24]}-{kind}"

    def resolve(self, ref: str) -> Row:
        kind = ref.split("-", 1)[-1]
        if kind not in TOOLS or ref != self.ref(kind):
            raise ValueError("Evidence outside this snapshot")
        return {"id": ref, **json.loads(self.payload)[kind]}

    def get(self, kind: str) -> Row:
        return self.resolve(self.ref(kind))


def freeze(
    run: str,
    rows: list[Row],
    cutoff: datetime,
    images: dict[str, str],
    signals: list[Row] | None = None,
) -> Snapshot:
    low = cutoff - timedelta(seconds=180)
    visible = sorted(
        [r for r in rows if r["run_id"] == run and low <= r["ts"] < cutoff],
        key=lambda r: r["ts"],
    )
    buckets: list[list[Row]] = [[] for _ in range(18)]
    for r in visible:
        buckets[int((r["ts"] - low).total_seconds() // 10)].append(r)
    metrics = []
    for group in buckets:
        metrics.append(
            {
                "count": len(group),
                "review": sum(r["route"] == "review" for r in group),
                "timeouts": sum(r["status"] == "timeout" for r in group),
                "backlog": group[-1]["backlog"] if group else None,
            }
        )
    recent = [r for b in buckets[-6:] for r in b]
    selected = sorted(
        recent,
        key=lambda r: (r["status"] != "timeout", r["route"] != "review", r["ts"]),
    )
    trace = selected[0] if selected else None
    trace_data = {}
    if trace:
        trace_data = {
            "trace_id": trace["trace_id"],
            "ts": trace["ts"].isoformat(),
            "status": trace["status"],
            "latency": trace["latency_ms"],
            "score": trace["score"],
            "route": trace["route"],
            "spans": [],
            "logs": [],
        }
        end_ns = (
            (trace["ts"] - datetime(1970, 1, 1, tzinfo=UTC))
            // timedelta(microseconds=1)
            * 1000
        )
        for event in signals or []:
            if (
                event.get("kind") != "request"
                or event.get("run_id") != run
                or event["trace_id"] != trace["trace_id"]
            ):
                continue
            span = event["span"]
            if (
                span["end_ns"] == end_ns
                and span["status"]
                == ("ERROR" if trace["status"] == "timeout" else "UNSET")
                and event["log"]["event"] == trace["status"]
                and span["attributes"]["request.id"] == trace["trace_id"]
                and trace["latency_ms"] is not None
                and span["end_ns"] - span["start_ns"]
                == round(trace["latency_ms"] * 1e6)
            ):
                trace_data["spans"] = [
                    {
                        k: span[k]
                        for k in ("trace", "span", "start_ns", "end_ns", "status")
                    }
                ]
                trace_data["logs"] = [{"event": event["log"]["event"]}]
                break
    configs: list[Row] = []
    for r in visible:
        if (
            not configs
            or configs[-1]["version"] != r["config"]
            or configs[-1]["threshold"] != r["threshold"]
        ):
            configs.append(
                {
                    "at": r["ts"].isoformat(),
                    "version": r["config"],
                    "threshold": r["threshold"],
                }
            )
    scores = [r["score"] for r in recent if r["score"] is not None]
    comparison = {}
    if configs and all(c["threshold"] is not None for c in configs):
        comparison = {
            "count": len(scores),
            "old_reviews": sum(s < configs[0]["threshold"] for s in scores),
            "new_reviews": sum(s < configs[-1]["threshold"] for s in scores),
        }
    ratios = [
        r["sharpness"] / r["reference_sharpness"]
        for r in recent
        if r["sharpness"] is not None and r["reference_sharpness"]
    ]
    samples: list[Row] = []
    for r in selected:
        if len(samples) >= 3:
            break
        if all(
            key in images and 0 < len(images[key]) <= 256_000
            for key in (r["crop"], r["reference"])
        ):
            samples.append(
                {
                    "trace_id": r["trace_id"],
                    "sharpness": r["sharpness"],
                    "reference": r["reference_sharpness"],
                    "observed_jpeg": images[r["crop"]],
                    "reference_jpeg": images[r["reference"]],
                }
            )
    valid = (
        len(configs) <= 5
        and len({c["version"] for c in configs}) == len(configs)
        and all(
            r["status"] in ("ok", "timeout")
            and r["threshold"] is not None
            and r["config"] is not None
            and r["latency_ms"] is not None
            and (
                (r["status"] == "ok" and r["score"] is not None)
                or (
                    r["status"] == "timeout"
                    and r["score"] is None
                    and r["route"] == "review"
                )
            )
            for r in visible
        )
    )
    payload = {
        TOOLS[0]: {"windows": metrics, "complete": valid and all(buckets)},
        TOOLS[1]: {
            "pairs": samples,
            "ratio": round(median(ratios), 4) if ratios else None,
            "degraded": sum(x < 0.4 for x in ratios),
            "measured": len(ratios),
        },
        TOOLS[2]: trace_data,
        TOOLS[3]: {"changes": configs[-5:]},
        TOOLS[4]: comparison,
    }
    return Snapshot(run, cutoff, json.dumps(payload, sort_keys=True, allow_nan=False))


def server(snapshot: Snapshot) -> FastMCP:
    mcp = FastMCP("IncidentQ read-only")

    @mcp.tool()
    def get_station_metrics() -> Row:
        return snapshot.get(TOOLS[0])

    @mcp.tool()
    def compare_image_samples() -> Row:
        return snapshot.get(TOOLS[1])

    @mcp.tool()
    def trace_inspection() -> Row:
        return snapshot.get(TOOLS[2])

    @mcp.tool()
    def get_config_history() -> Row:
        return snapshot.get(TOOLS[3])

    @mcp.tool()
    def simulate_threshold() -> Row:
        return snapshot.get(TOOLS[4])

    @mcp.tool()
    def search_runbooks(topic: Topic) -> Row:
        return {"matches": search(topic)}

    @mcp.tool()
    def find_prior_incidents(topic: Topic) -> Row:
        return {"matches": search(topic, True)}

    return mcp
