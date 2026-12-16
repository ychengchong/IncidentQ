"""Local SDK spans in simulated UTC, with no global provider or network exporter."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode
from psycopg.types.json import Jsonb

from incidentiq.detection.windows import FEATURES, aggregate
from incidentiq.storage.replay import DB

Row = dict[str, Any]
ROOT = Path("artifacts/telemetry")


def records(run: Row) -> list[Row]:
    provider = TracerProvider(shutdown_on_exit=False)
    sink = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(sink))
    tracer = provider.get_tracer("incidentiq.simulator")
    events = []
    version = None
    for r in run["rows"]:
        if not run["start"] <= r["ts"] < run["cutoff"]:
            continue
        end = (
            (r["ts"] - datetime(1970, 1, 1, tzinfo=UTC))
            // timedelta(microseconds=1)
            * 1000
        )
        attributes = {
            "request.id": r["trace_id"],
            "model.version": run["model"],
            "route": r["route"],
            "status": r["status"],
            "config.version": r["config"],
        }
        span = tracer.start_span(
            "inspection.infer",
            start_time=end - round(r["latency_ms"] * 1e6),
            attributes=attributes,
        )
        failure = r["status"] != "ok"
        if failure:
            span.set_status(StatusCode.ERROR, r["status"])
            span.add_event("deadline.exceeded", timestamp=end)
        span.end(end_time=end)
        if version != r["config"]:
            version = r["config"]
            events.append(
                {
                    "kind": "config",
                    "ts": r["ts"].isoformat(),
                    "version": version,
                    "threshold": r["threshold"],
                }
            )
    provider.shutdown()
    for s in sink.get_finished_spans():
        assert s.context and s.attributes
        events.append(
            {
                "kind": "request",
                "trace_id": s.attributes["request.id"],
                "span": {
                    "name": s.name,
                    "trace": format(s.context.trace_id, "032x"),
                    "span": format(s.context.span_id, "016x"),
                    "start_ns": s.start_time,
                    "end_ns": s.end_time,
                    "attributes": dict(s.attributes),
                    "status": s.status.status_code.name,
                    "events": [e.name for e in s.events],
                },
                "log": {
                    "level": "ERROR"
                    if s.status.status_code == StatusCode.ERROR
                    else "INFO",
                    "event": s.attributes["status"],
                },
            }
        )
    for w in aggregate(run["rows"], run["start"]):
        if w.start + 10 > (run["cutoff"] - run["start"]).total_seconds():
            break
        events.append(
            {
                "kind": "metrics",
                "start": w.start,
                "count": w.count,
                "values": dict(zip(FEATURES, w.values, strict=True)),
                "missing": w.missing,
                "warning": w.count == 0 or any(w.missing),
                "eligible": w.eligible,
            }
        )
    return events


def persist(db: DB, run: Row) -> str:
    """Keep one immutable, checksum-addressed snapshot per input stream."""
    ROOT.mkdir(parents=True, exist_ok=True)
    db.execute("""CREATE TABLE IF NOT EXISTS telemetry_snapshots (
        run_id text, input_hash text, digest text, signals jsonb,
        PRIMARY KEY(run_id,input_hash))""")
    key = hashlib.sha256(
        json.dumps(run, default=str, sort_keys=True).encode()
    ).hexdigest()
    prior = db.execute(
        "SELECT digest FROM telemetry_snapshots WHERE run_id=%s AND input_hash=%s",
        (run["id"], key),
    ).fetchone()
    if prior:
        path = ROOT / f"{prior['digest']}.jsonl"
        if (
            path.exists()
            and hashlib.sha256(path.read_bytes()).hexdigest() == prior["digest"]
        ):
            return str(prior["digest"])
        stored = db.execute(
            "SELECT signals FROM telemetry_snapshots WHERE run_id=%s AND input_hash=%s",
            (run["id"], key),
        ).fetchone()
        assert stored
        signals = stored["signals"]
    else:
        signals = records(run)
    payload = "".join(
        json.dumps({"run_id": run["id"], **s}, sort_keys=True) + "\n" for s in signals
    ).encode()
    digest = hashlib.sha256(payload).hexdigest()
    path = ROOT / f"{digest}.jsonl"
    if prior and prior["digest"] != digest:
        raise ValueError("Stored snapshot mismatch")
    if not path.exists():
        with path.open("xb") as f:
            f.write(payload)
    if path.read_bytes() != payload:
        raise ValueError("Telemetry checksum mismatch")
    if not prior:
        db.execute(
            "INSERT INTO telemetry_snapshots VALUES (%s,%s,%s,%s)",
            (run["id"], key, digest, Jsonb(signals)),
        )
    return digest
