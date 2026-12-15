from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("torchvision")

from PIL import Image

from incidentiq.vision.calibrate import (
    calibration_error,
    routing_summary,
    select_threshold,
    temperature_scale,
)
from incidentiq.vision.model import FILL, padded
from incidentiq.vision.predict import Classifier, probabilities, route


def test_aspect_ratio_and_padding() -> None:
    view = padded(Image.new("RGB", (100, 50), "red"))
    assert view.size == (224, 224)
    assert view.getpixel((0, 55)) == FILL
    assert view.getpixel((0, 56)) == (255, 0, 0)
    assert view.getpixel((0, 168)) == FILL


def test_temperature_and_ece() -> None:
    scores = np.array([[1000.0, 999.0], [1.0, 0.0], [2.0, 1.0], [2.0, 1.0]])
    y = np.array([0, 0, 0, 1])
    t = temperature_scale(scores, y)
    p = probabilities(scores, t)
    assert p[:, 0] == pytest.approx([0.75] * 4, abs=0.003)
    assert calibration_error(p.max(axis=1), p.argmax(axis=1) == y) < 0.003
    with pytest.raises(ValueError):
        probabilities(scores, 0)


def test_threshold_keeps_ties_and_maximizes_coverage() -> None:
    conf = np.array([0.4, 0.6, 0.6, 0.8, 0.9])
    good = np.array([False, True, False, True, True])
    assert select_threshold(conf, good) == (0.8, True)
    assert select_threshold(conf, ~good) == (0.95, False)
    assert route(0.8, 0.8, False) == "automatic"
    assert route(0.799, 0.8, False) == "review"
    assert route(0.99, 0.8, True) == "review"
    with pytest.raises(ValueError):
        route(float("nan"), 0.8, False)


def test_no_automatic_cases() -> None:
    report = routing_summary(np.array([0.5]), np.array([True]), ["a"], 0.9)
    assert report["coverage"] == 0
    assert report["error"] is None and report["precision_ci95"] is None


def test_checksum_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("incidentiq.vision.predict.OUT", tmp_path)
    (tmp_path / "tuned.pt").write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="checksum"):
        Classifier("tuned", "wrong")
