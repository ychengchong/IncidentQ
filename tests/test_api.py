import os
from io import BytesIO

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("psycopg")
pytest.importorskip("torchvision")
from httpx import ASGITransport, AsyncClient
from PIL import Image

from incidentiq.api.app import app
from incidentiq.storage.replay import connect, evidence, read_run
from incidentiq.vision.predict import Prediction


@pytest.mark.asyncio
async def test_single_crop(monkeypatch: pytest.MonkeyPatch) -> None:
    class Predictor:
        def predict(self, crop: Image.Image) -> Prediction:
            assert crop.size == (24, 12) and crop.mode == "RGB"
            return Prediction("test", 0.7, "fixture", 2.0, "automatic")

    monkeypatch.setattr("incidentiq.api.app.model", Predictor)
    data = BytesIO()
    Image.new("L", (24, 12)).save(data, format="PNG")
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post("/v1/predict", content=data.getvalue())
        assert response.status_code == 200
        assert response.json()["route"] == "automatic"


@pytest.mark.asyncio
async def test_bad_image() -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (
            await client.post("/v1/predict", content=b"not an image")
        ).status_code == 422
        assert (
            await client.post("/v1/predict", content=b"x" * 4_000_001)
        ).status_code == 413


@pytest.mark.skipif(
    os.getenv("INCIDENTIQ_TEST_DB") != "1",
    reason="Requires the local demo cluster and seed 61",
)
@pytest.mark.asyncio
async def test_replay_database() -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (await client.get("/v1/incidents/missing")).status_code == 404
        shift = (await client.get("/v1/incidents/R612")).json()
        assert (
            shift["stats"]["throughput"]
            == sum(w["total"] for w in shift["windows"])
            == 720
        )
        assert shift["stats"]["rate"] == pytest.approx(
            sum(w["reviews"] for w in shift["windows"]) / 720
        )
        for w in shift["windows"]:
            assert w["reviews"] == sum(r["route"] == "review" for r in w["records"])
            ref = w["diagnosis"]["ref"]
            if ref:
                assert ref in {r["trace_id"] for r in w["records"]}
                assert (
                    await client.get(f"/v1/incidents/R612/evidence/{ref}")
                ).status_code == 200
                assert (
                    await client.get(f"/v1/incidents/R613/evidence/{ref}")
                ).status_code == 404
    with connect() as db, db.transaction(force_rollback=True):
        db.execute(
            "UPDATE shifts SET cutoff=start_at+interval '10 seconds' WHERE id='R611'"
        )
        db.execute(
            "UPDATE inspections SET status='timeout' WHERE run_id='R611' AND bucket=0"
        )
        run = read_run(db, "R611")
        assert run and run["stats"]["throughput"] == 20
        assert run["stats"]["p95_ms"] is None
        assert run["stats"]["error_rate"] == 1
        assert run["windows"][0]["diagnosis"]["title"] == "Insufficient evidence"
        assert evidence(db, "R611", "R611-0020")
        assert evidence(db, "R611", "R611-0021") is None
