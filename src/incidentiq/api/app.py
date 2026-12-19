"""Local incident browser, on-demand inference and optional sandbox reviews."""

import io
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image
from starlette.concurrency import run_in_threadpool

from incidentiq.storage.replay import Row, connect, evidence, read_run
from incidentiq.vision.predict import Classifier, Prediction

app = FastAPI(title="IncidentQ", docs_url=None, redoc_url=None)
if find_spec("mcp") and find_spec("langgraph"):
    from .reviews import router

    app.include_router(router)
WEB = Path("web/dist")


@app.get("/metrics")
def metrics() -> Response:
    from prometheus_client import (
        CONTENT_TYPE_LATEST,
        CollectorRegistry,
        Gauge,
        generate_latest,
    )

    registry = CollectorRegistry()
    metrics = {
        name: Gauge("incidentiq_replay_" + name, help_text, ["run"], registry=registry)
        for name, help_text in {
            "requests": "Number of recorded requests",
            "timeouts": "Requests exceeding the deadline",
            "reviews": "Inspections routed to review",
            "peak_backlog": "Peak recorded queue depth",
            "missing": "Successful requests missing a score or timing",
            "p95_seconds": "Successful inference p95 latency",
        }.items()
    }
    with connect() as db:
        for row in db.execute("""SELECT run_id,count(*) requests,count(*) FILTER(WHERE status='timeout') timeouts,
           count(*) FILTER(WHERE route='review') reviews,max(backlog) peak_backlog,
           count(*) FILTER(WHERE status='ok' AND (score IS NULL OR latency_ms IS NULL)) missing,
           percentile_cont(.95) WITHIN GROUP(ORDER BY latency_ms) FILTER(WHERE status='ok')/1000 p95_seconds
           FROM visible_inspections GROUP BY run_id"""):
            for key, gauge in metrics.items():
                if row[key] is not None:
                    gauge.labels(row["run_id"]).set(row[key])
    return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)


@app.get("/v1/incidents")
def incidents() -> list[Row]:
    with connect() as db:
        return list(
            db.execute(
                "SELECT id,start_at,cutoff,model FROM shifts ORDER BY start_at,id"
            )
        )


@app.get("/v1/incidents/{run_id}")
def detail(run_id: str) -> Row:
    with connect() as db:
        run = read_run(db, run_id)
        if run is None:
            raise HTTPException(404, "Unknown shift")
        run["images"] = {
            r["ref"]: r["jpeg"]
            for r in db.execute(
                """SELECT ref,jpeg FROM crops
            WHERE ref IN (SELECT crop FROM visible_inspections WHERE run_id=%s
            UNION SELECT reference FROM visible_inspections WHERE run_id=%s)""",
                (run_id, run_id),
            )
        }
        return run


@app.get("/v1/incidents/{run_id}/evidence/{trace_id}")
def trace(run_id: str, trace_id: str) -> Row:
    with connect() as db:
        row = evidence(db, run_id, trace_id)
    if row is None:
        raise HTTPException(404, "Unknown trace for this shift")
    return row


@lru_cache(maxsize=1)
def model() -> Classifier:
    return Classifier.selected()


def infer(data: bytes) -> Prediction:
    try:
        with Image.open(io.BytesIO(data), formats=["JPEG", "PNG"]) as image:
            if image.width * image.height > 4_000_000:
                raise HTTPException(413, "Crop exceeds four megapixels")
            crop = image.convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, "Expected a JPEG or PNG component crop") from exc
    return model().predict(crop)


@app.post("/v1/predict")
async def predict(request: Request) -> Prediction:
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 4_000_000:
            raise HTTPException(413, "Crop exceeds 4 MB")
        data.extend(chunk)
    return await run_in_threadpool(infer, bytes(data))


@app.get("/replay")
def replay() -> FileResponse:
    return FileResponse(WEB / "index.html")


app.mount("/", StaticFiles(directory=WEB, html=True, check_dir=False), name="dashboard")
