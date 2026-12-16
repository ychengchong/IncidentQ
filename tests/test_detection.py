from datetime import UTC, datetime, timedelta

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("torch")
pytest.importorskip("sklearn")
from incidentiq.detection.models import Scaling, autoencoder
from incidentiq.detection.windows import Window, aggregate, alerts, limit


def test_window_boundaries_and_missing_measurements() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    rows = [
        {
            "ts": start + timedelta(seconds=t),
            "status": "timeout",
            "score": None,
            "latency_ms": 150,
            "sharpness": 3.0,
            "route": "review",
            "backlog": i,
        }
        for i, t in enumerate([*range(10), 10, 360])
    ]
    windows = aggregate(rows, start)
    assert len(windows) == 36
    assert windows[0].eligible and windows[0].values == (
        1.0,
        1.0,
        3.0,
        None,
        None,
        9,
        1.0,
    )
    assert windows[0].missing == [False, False, False, True, True, False, False]
    assert windows[1].count == 1 and not windows[1].eligible
    assert all(w.count == 0 and all(w.missing) for w in windows[2:])


def test_streak_gap_and_merge() -> None:
    windows = [Window(i * 10, 20, (1.0,)) for i in range(14)]
    scores = np.array(
        [1.0, 1.0, 0.0, 1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 0.0]
    )
    assert alerts(windows, scores, 0.5) == [20, 130]
    assert alerts(windows, np.ones(14), 0.5) == [20]
    windows[1] = Window(10, 9, (1.0,))
    assert alerts(windows, scores, 0.5) == [50, 130]
    assert not alerts([windows[0], windows[2]], np.ones(2), 0.5)
    assert limit([windows], scores[None, :]) == 1
    assert not alerts(windows, scores, 1)
    with pytest.raises(ValueError):
        limit([windows[:2]], scores[None, :2])


def test_training_only_imputation() -> None:
    import torch

    scaler = Scaling.learn(np.stack([np.ones(7), np.ones(7) * 3]))
    x = scaler.apply(np.array([[10.0, np.nan, 1.0, 2.0, 3.0, 4.0, 5.0]]))
    assert x.tolist() == [[8, 0, -1, 0, 1, 2, 3, 0, 1, 0, 0, 0, 0, 0]]
    assert autoencoder()(torch.from_numpy(x)).shape == (1, 14)
    with pytest.raises(ValueError):
        Scaling.learn(np.full((2, 7), np.nan))


def test_offline_scoring_counts_misses_and_healthy_runs() -> None:
    pytest.importorskip("opentelemetry.sdk")
    pytest.importorskip("psycopg")
    from incidentiq.evaluation.detection import summarize

    cases = [
        {"mode": m, "run": str(i), "onset": 120}
        for i, m in enumerate(["clean", "blur", "threshold", "timeout"])
    ]
    result = summarize([[20, 100], [110, 220], [140], [210]], cases)
    assert result["false_alarms"] == ["0"]
    assert result["misses"] == ["1"]
    assert result["detected"] == 2 and result["median_delay_s"] == 55
