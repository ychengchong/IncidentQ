"""Healthy-only fitting, calibration and scoring. No scenario or time features."""

import json
import pickle
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from sklearn.ensemble import IsolationForest  # type: ignore[import-untyped]
from torch import nn

from .windows import FEATURES, Window, limit


def matrix(shifts: list[list[Window]]) -> np.ndarray:
    return np.array([[w.values for w in shift] for shift in shifts], dtype=float)


def eligible(shifts: list[list[Window]]) -> np.ndarray:
    return np.array([[w.eligible for w in shift] for shift in shifts])


@dataclass
class Scaling:
    fill: np.ndarray
    mean: np.ndarray
    scale: np.ndarray

    @classmethod
    def learn(cls, x: np.ndarray) -> "Scaling":
        if np.isnan(x).all(axis=0).any():
            raise ValueError("No healthy training measurement for a feature")
        fill = np.nanmedian(x, axis=0)
        clean = np.where(np.isnan(x), fill, x)
        std = clean.std(axis=0)
        return cls(fill, clean.mean(axis=0), np.where(std < 1e-9, 1.0, std))

    def apply(self, x: np.ndarray) -> np.ndarray:
        missing = np.isnan(x)
        scaled = (np.where(missing, self.fill, x) - self.mean) / self.scale
        return np.concatenate([scaled, missing], axis=-1).astype(np.float32)


def autoencoder() -> nn.Sequential:
    return nn.Sequential(
        nn.Linear(14, 8),
        nn.ReLU(),
        nn.Linear(8, 3),
        nn.ReLU(),
        nn.Linear(3, 8),
        nn.ReLU(),
        nn.Linear(8, 14),
    )


@dataclass
class Detectors:
    scaling: Scaling
    forest: IsolationForest
    net: nn.Sequential
    thresholds: dict[str, float]
    curve: list[list[float]]

    def score(
        self, shifts: list[list[Window]]
    ) -> tuple[dict[str, np.ndarray], np.ndarray]:
        raw = matrix(shifts)
        x = self.scaling.apply(raw)
        with torch.inference_mode():
            tensor = torch.from_numpy(x)
            residual = (self.net(tensor) - tensor).square().numpy()
        return {
            "rule": raw[:, :, 0],
            "forest": -self.forest.score_samples(x.reshape(-1, 14)).reshape(
                x.shape[:2]
            ),
            "autoencoder": residual.mean(axis=-1),
        }, residual

    def save(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        torch.save(self.net.state_dict(), directory / "autoencoder.pt")
        (directory / "forest.pkl").write_bytes(pickle.dumps(self.forest))
        (directory / "settings.json").write_text(
            json.dumps(
                {
                    "features": FEATURES,
                    "thresholds": self.thresholds,
                    "curve": self.curve,
                    "scaling": {k: v.tolist() for k, v in vars(self.scaling).items()},
                },
                indent=2,
            )
        )


def fit(
    training: list[list[Window]], validation: list[list[Window]], seed: int
) -> Detectors:
    torch.manual_seed(seed)
    train = matrix(training)[eligible(training)]
    valid = matrix(validation)[eligible(validation)]
    scaling = Scaling.learn(train)
    features = scaling.apply(train)
    forest = IsolationForest(n_estimators=100, random_state=seed).fit(features)
    x = torch.from_numpy(features)
    check = torch.from_numpy(scaling.apply(valid))
    net = autoencoder()
    optimizer = torch.optim.Adam(net.parameters(), lr=0.003)
    curve = []
    for _ in range(40):
        for batch in torch.randperm(len(x)).split(64):
            optimizer.zero_grad()
            loss = (net(x[batch]) - x[batch]).square().mean()
            loss.backward()
            optimizer.step()
        with torch.no_grad():
            curve.append([float((net(t) - t).square().mean()) for t in (x, check)])
    models = Detectors(scaling, forest, net.eval(), {}, curve)
    scores, _ = models.score(validation)
    models.thresholds = {k: limit(validation, s) for k, s in scores.items()}
    center = np.median(train[:, 0])
    mad = np.median(abs(train[:, 0] - center))
    models.thresholds["rule"] = float(max(center + 3 * mad, models.thresholds["rule"]))
    return models
