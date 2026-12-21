import os
from pathlib import Path

import pytest

pytest.importorskip("mcp")
pytest.importorskip("torchvision")
pytest.importorskip("opentelemetry.sdk")
from httpx import ASGITransport, AsyncClient

from incidentiq import seed
from incidentiq.api.app import app, worker
from incidentiq.evaluation.investigation import run
from incidentiq.evaluation.release import detection
from incidentiq.storage.replay import Row


def test_seed_rejects_different_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = tmp_path / "predictions.json"
    cache.write_bytes(b"local experiment")
    monkeypatch.setattr(seed, "CACHE", cache)
    with pytest.raises(ValueError, match="Different prediction"):
        seed.install()
    assert cache.read_bytes() == b"local experiment"


def test_late_alert_counts_as_miss() -> None:
    rows: list[Row] = [
        {"mode": "clean", "run": "x"},
        {"mode": "blur", "onset": 120, "run": "y"},
    ]
    result = detection([[20], [220]], rows)
    assert result["fp"] == result["fn"] == 1 and result["f1"] == 0


@pytest.mark.asyncio
async def test_pilot_cannot_target_test_set() -> None:
    with pytest.raises(ValueError, match="development-only"):
        await run(True, False, True)


@pytest.mark.asyncio
async def test_worker_no_model_or_review_access(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("INCIDENTQ_WEIGHTS", str(tmp_path))
    async with AsyncClient(
        transport=ASGITransport(app=worker), base_url="http://test"
    ) as client:
        assert (await client.get("/readyz")).json()["inference"] == "recorded only"
        assert (await client.get("/v1/incidents")).status_code == 404


@pytest.mark.skipif(
    os.getenv("INCIDENTIQ_TEST_DB") != "1", reason="requires seeded database"
)
@pytest.mark.asyncio
async def test_recorded_api_is_read_only() -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (await client.get("/readyz")).status_code == 200
        path = "/v1/incidents/R613"
        before = (await client.get(path + "/recovery")).json()
        report = (await client.post(path + "/investigations")).json()
        assert report["report"]["status"] == "escalated"
        assert "search_runbooks" in report["tools"]
        assert (await client.get(path + "/recovery")).json() == before
        assert (
            await client.post("/v1/incidents/R999/investigations")
        ).status_code == 404
        metrics = (await client.get("/metrics")).text
        assert "R613" not in metrics and "incidentq_tool_seconds_count" in metrics
