"""Select the model and routing thresholds from clean validation crops only."""

import json

import numpy as np
import torch
from sklearn.metrics import f1_score  # type: ignore[import-untyped]

from .manifest import verify_archive
from .model import OUT, samples
from .predict import FILES, Classifier, probabilities


def temperature_scale(scores: np.ndarray, y: np.ndarray) -> float:
    def loss(t: float) -> float:
        p = probabilities(scores, t)[np.arange(len(y)), y]
        return float(-np.log(np.maximum(p, 1e-300)).mean())

    return float(min(np.geomspace(0.01, 100, 801), key=loss))


def select_threshold(conf: np.ndarray, correct: np.ndarray) -> tuple[float, bool]:
    # Ascending distinct scores maximize coverage without breaking ties.
    for t in np.unique(conf):
        if correct[conf >= t].mean() >= 0.95:
            return float(t), True
    return 0.95, False


def calibration_error(confidence: np.ndarray, correct: np.ndarray) -> float:
    bins = np.minimum((confidence * 10).astype(int), 9)
    return float(
        sum(
            abs((correct[bin_mask] - confidence[bin_mask]).sum())
            for bin_mask in (bins == i for i in range(10))
        )
        / len(correct)
    )


def routing_summary(
    conf: np.ndarray, correct: np.ndarray, groups: list[str], threshold: float
) -> dict[str, object]:
    accepted = conf >= threshold
    hits = accepted & correct
    n = int(accepted.sum())
    # Bootstrap whole capture groups, including all their component crops.
    ids = np.array(groups)
    counts = np.array(
        [[hits[ids == g].sum(), accepted[ids == g].sum()] for g in sorted(set(groups))]
    )
    draws = np.random.default_rng(61).integers(len(counts), size=(5000, len(counts)))
    boot = counts[draws].sum(axis=1)
    boot = boot[boot[:, 1] > 0]
    return {
        "total": len(conf),
        "automatic": n,
        "correct_automatic": int(hits.sum()),
        "coverage": n / len(conf),
        "precision": float(hits.sum() / n) if n else None,
        "error": float((n - hits.sum()) / n) if n else None,
        "precision_ci95": np.quantile(boot[:, 0] / boot[:, 1], [0.025, 0.975]).tolist()
        if n
        else None,
    }


def main() -> None:
    verify_archive()
    torch.set_num_threads(6)
    training = json.loads((OUT / "training.json").read_text())
    images, y, groups = samples("validation")
    models = {}
    validation = {}
    scores = {}
    for name, file in FILES.items():
        checksum = training["checksums"][file]
        classifier = Classifier(name, checksum)
        logits = np.stack([classifier.logits(im) for im in images])
        t = temperature_scale(logits, y)
        p = probabilities(logits, t)
        conf = p.max(axis=1)
        pred = p.argmax(axis=1)
        scores[name] = float(f1_score(y, pred, average="macro"))
        threshold, met = select_threshold(conf, pred == y)
        models[name] = {"checksum": checksum, "temperature": t, "threshold": threshold}
        validation[name] = {
            "macro_f1": scores[name],
            "target_met": met,
            "raw_ece": calibration_error(
                probabilities(logits, 1).max(axis=1), pred == y
            ),
            "ece": calibration_error(conf, pred == y),
            **routing_summary(conf, pred == y, groups, threshold),
        }
    chosen = max(scores, key=scores.__getitem__)
    policy = {
        "selected": chosen,
        "models": models,
        "validation": validation,
        "blur_radius": 2.0,
    }
    (OUT / "policy.json").write_text(json.dumps(policy, indent=2))
    print(json.dumps(policy, indent=2))


if __name__ == "__main__":
    main()
