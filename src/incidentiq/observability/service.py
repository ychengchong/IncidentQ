"""Bounded operational metrics. Offline simulator telemetry stays in capture.py."""

import os
from collections.abc import Awaitable, Callable
from time import perf_counter

from fastapi import FastAPI, Request, Response
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    REGISTRY,
    Counter,
    Histogram,
    generate_latest,
)

from incidentiq.storage.replay import connect

requests = Histogram(
    "incidentq_request_seconds",
    "Handler duration excluding response streaming",
    ("route", "status"),
)
confidence = Histogram(
    "incidentq_confidence",
    "Online prediction confidence",
    buckets=(0.25, 0.5, 0.75, 0.9, 0.95, 0.99, 1),
)
inference = Histogram(
    "incidentq_inference_seconds", "Classifier forward and preprocessing"
)
classes = Counter("incidentq_predictions", "Online predictions", ("component", "route"))
diagnoses = Histogram(
    "incidentq_investigation_seconds",
    "Recorded decision replay including MCP",
    ("cause", "status"),
)
tools = Histogram(
    "incidentq_tool_seconds",
    "MCP invocation including evidence validation",
    ("tool", "result"),
)
tracer = trace.get_tracer("incidentq.api")


def configure(app: FastAPI) -> None:
    if os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"):
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
            OTLPSpanExporter,
        )

        provider = TracerProvider(
            resource=Resource.create({"service.name": "incidentq"})
        )
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        trace.set_tracer_provider(provider)

    @app.middleware("http")
    async def observe(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        start = perf_counter()
        status = 500
        with tracer.start_as_current_span(
            "http", record_exception=False, set_status_on_exception=False
        ) as span:
            try:
                response = await call_next(request)
                status = response.status_code
                return response
            finally:
                route = getattr(request.scope.get("route"), "path", "other")
                span.update_name(request.method + " " + route)
                span.set_attribute("http.response.status_code", status)
                run = request.path_params.get("run_id", "")
                if (
                    run.startswith("R")
                    and run[1:].isascii()
                    and run[1:].isdigit()
                    and len(run) <= 20
                ):
                    span.set_attribute("incident.id", run)
                if status >= 500:
                    span.set_status(trace.StatusCode.ERROR)
                requests.labels(route, str(status)).observe(perf_counter() - start)


def metrics() -> Response:
    from prometheus_client import CollectorRegistry, Gauge

    registry = CollectorRegistry()
    with connect() as db:
        row = db.execute("""
        WITH rates AS (
          SELECT run_id,bucket,rate>0 AND total>=10 active FROM window_stats w JOIN shifts s ON w.run_id=s.id
          WHERE (bucket+1)*interval '10 seconds' <= s.cutoff-s.start_at
        ), flagged AS (
          SELECT DISTINCT a.run_id FROM rates a JOIN rates b ON a.run_id=b.run_id AND a.bucket+1=b.bucket
          WHERE a.active AND b.active
        )
        SELECT count(*) requests,count(*) FILTER(WHERE status='timeout') timeouts,
          count(*) FILTER(WHERE route='review') reviews,max(backlog) peak_backlog,
          count(*) FILTER(WHERE status='ok' AND (score IS NULL OR latency_ms IS NULL)) missing,
          avg(sharpness / nullif(reference_sharpness,0)) sharpness_ratio,
          (SELECT count(*) FROM flagged) alerted_shifts,
          percentile_cont(.95) WITHIN GROUP(ORDER BY latency_ms) FILTER(WHERE status='ok')/1000 p95_seconds
        FROM visible_inspections""").fetchone()
        for key, value in (row or {}).items():
            if value is not None:
                Gauge(
                    "incidentiq_replay_" + key,
                    "Recorded shifts, aggregate " + key,
                    registry=registry,
                ).set(value)
        enabled = db.execute(
            "SELECT to_regclass('recovery_events') IS NOT NULL AS enabled"
        ).fetchone()
        if enabled and enabled["enabled"]:
            audit = Gauge(
                "incidentq_recovery_events",
                "Durable sandbox event counts",
                ["event"],
                registry=registry,
            )
            for item in db.execute(
                "SELECT event,count(*) n FROM recovery_events GROUP BY event"
            ):
                audit.labels(item["event"]).set(item["n"])
    return Response(
        generate_latest(REGISTRY) + generate_latest(registry),
        media_type=CONTENT_TYPE_LATEST,
    )
