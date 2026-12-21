"""Local incident browser, on-demand inference and optional sandbox reviews."""

import io
import os
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from starlette.concurrency import run_in_threadpool

from incidentiq.observability import service
from incidentiq.storage.replay import Row, connect, evidence, read_run
from incidentiq.vision.predict import Classifier, Prediction

worker = FastAPI(title="IncidentQ inference", docs_url=None, redoc_url=None)
app = FastAPI(title="IncidentQ", docs_url=None, redoc_url=None)
if find_spec("mcp") and find_spec("langgraph"):
    from .reviews import router

    app.include_router(router)
WEB = Path("web/dist")


service.configure(app)
app.get("/metrics")(service.metrics)


@worker.get("/healthz")
@app.get("/healthz")
def health() -> Row:
    return {"status": "alive"}


@worker.get("/readyz")
def worker_readiness() -> Row:
    if not (
        Path(os.getenv("INCIDENTQ_WEIGHTS", "artifacts/vision")) / "policy.json"
    ).is_file():
        return {"status": "ready", "inference": "recorded only"}
    try:
        return {"status": "ready", "inference": model().version}
    except (ValueError, OSError, RuntimeError) as exc:
        raise HTTPException(503, "Invalid checkpoint") from exc


@app.get("/readyz")
def readiness() -> Row:
    from psycopg import Error

    try:
        with connect() as db:
            row = db.execute(
                "SELECT count(*) n FROM shifts s JOIN telemetry_snapshots t ON s.id=t.run_id WHERE id IN ('R611','R612','R613','R614')"
            ).fetchone()
            if not row or row["n"] != 4:
                raise HTTPException(503, "Seed incomplete")
    except (Error, OSError, ValueError) as exc:
        raise HTTPException(503, "Database unavailable") from exc
    if endpoint := os.getenv("INCIDENTQ_WORKER_URL"):
        try:
            response = httpx.get(endpoint + "/readyz", trust_env=False, timeout=3)
            return dict(response.raise_for_status().json())
        except (httpx.HTTPError, ValueError) as exc:
            raise HTTPException(503, "Inference worker unavailable") from exc
    return worker_readiness()


@app.get("/replay.json")
@app.get("/investigations.json")
def export(request: Request) -> FileResponse:
    name = Path(request.url.path).name
    source = Path("web/public") / name
    if not source.is_file():
        source = WEB / name
    if not source.is_file():
        raise HTTPException(404, "Run seed to create replay exports")
    return FileResponse(source, headers={"Cache-Control": "no-store"})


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
    try:
        result = model().predict(crop)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(
            503, "Install a verified policy and checkpoint for live inference"
        ) from exc
    return result


def observe_prediction(result: Prediction) -> Prediction:
    service.classes.labels(result.component, result.route).inc()
    service.confidence.observe(result.confidence)
    service.inference.observe(result.elapsed_ms / 1000)
    return result


@worker.post("/v1/predict")
@app.post("/v1/predict")
async def predict(request: Request) -> Prediction:
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 4_000_000:
            raise HTTPException(413, "Crop exceeds 4 MB")
        data.extend(chunk)
    with service.tracer.start_as_current_span(
        "inference", record_exception=False
    ) as span:
        if endpoint := os.getenv("INCIDENTQ_WORKER_URL"):
            try:
                async with httpx.AsyncClient(trust_env=False, timeout=15) as client:
                    reply = await client.post(
                        endpoint + "/v1/predict", content=bytes(data)
                    )
                if reply.status_code in (413, 422, 503):
                    raise HTTPException(
                        reply.status_code,
                        "Check input crop or worker model availability",
                    )
                result = Prediction(**reply.raise_for_status().json())
            except (httpx.HTTPError, TypeError, ValueError) as exc:
                raise HTTPException(503, "Inference worker unavailable") from exc
        else:
            result = await run_in_threadpool(infer, bytes(data))
        span.set_attribute("model.version", result.version)
        return observe_prediction(result)


@app.get("/replay")
def replay() -> FileResponse:
    return FileResponse(WEB / "index.html")


app.mount("/", StaticFiles(directory=WEB, html=True, check_dir=False), name="dashboard")
