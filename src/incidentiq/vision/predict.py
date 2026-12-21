"""Offline, single-crop inference with a frozen routing policy."""

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from .model import NAMES, NORMALIZE, OUT, digest, network, padded, shape_features

FILES = {"hog": "hog.npz", "frozen": "frozen.pt", "tuned": "tuned.pt"}


@dataclass(frozen=True)
class Prediction:
    component: str
    confidence: float
    version: str
    elapsed_ms: float
    route: str


def probabilities(logits: np.ndarray, temperature: float) -> np.ndarray:
    if not np.isfinite(logits).all() or not 0 < temperature < float("inf"):
        raise ValueError("Invalid logits or temperature")
    shifted = logits.astype(float) - logits.max(axis=-1, keepdims=True)
    weights = np.exp(shifted / temperature)
    return weights / weights.sum(axis=-1, keepdims=True)


def route(score: float, threshold: float, timed_out: bool) -> str:
    if not 0 <= score <= 1 or not 0 <= threshold <= 1:
        raise ValueError("Invalid score or threshold")
    return "review" if timed_out or score < threshold else "automatic"


class Classifier:
    def __init__(
        self, name: str, checksum: str, temperature: float = 1.0, threshold: float = 1.0
    ) -> None:
        path = Path(os.getenv("INCIDENTQ_WEIGHTS", str(OUT))) / FILES[name]
        if digest(path) != checksum:
            raise ValueError("Checkpoint checksum mismatch")
        self.version = f"{name}-{checksum[:12]}"
        self.temperature = temperature
        self.threshold = threshold
        self.net = None if name == "hog" else network()
        if self.net is None:
            with np.load(path) as data:
                self.coef = data["coef"]
                self.bias = data["bias"]
        else:
            self.net.load_state_dict(
                torch.load(path, map_location="cpu", weights_only=True)
            )

    @classmethod
    def selected(cls) -> "Classifier":
        policy = json.loads(
            (Path(os.getenv("INCIDENTQ_WEIGHTS", str(OUT))) / "policy.json").read_text()
        )
        name = policy["selected"]
        return cls(name, **policy["models"][name])

    @torch.inference_mode()
    def logits(self, image: Image.Image) -> np.ndarray:
        if self.net is None:
            return self.coef @ shape_features(image) + self.bias
        return self.net(NORMALIZE(padded(image)).unsqueeze(0))[0].numpy()

    def predict(
        self, image: Image.Image, deadline_ms: float | None = None
    ) -> Prediction:
        start = time.perf_counter()
        probs = probabilities(self.logits(image), self.temperature)
        idx = int(probs.argmax())
        score = float(probs[idx])
        elapsed = (time.perf_counter() - start) * 1000
        return Prediction(
            NAMES[idx],
            score,
            self.version,
            elapsed,
            route(
                score, self.threshold, deadline_ms is not None and elapsed > deadline_ms
            ),
        )
