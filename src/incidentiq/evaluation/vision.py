"""Evaluate the locked pilot policy on paired clean and blurred crops."""

import argparse
import json
import math
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFilter
from sklearn.metrics import confusion_matrix, f1_score, recall_score  # type: ignore[import-untyped]

from incidentiq.vision.calibrate import calibration_error, routing_summary
from incidentiq.vision.manifest import RIGHTS, verify_archive
from incidentiq.vision.model import NAMES, OUT, digest, padded, samples
from incidentiq.vision.predict import Classifier


def gallery(output: Path, rows: list[tuple[Image.Image, str, str]]) -> None:
    canvas = Image.new("RGB", (960, 42 + math.ceil(len(rows) / 4) * 280), "white")
    pen = ImageDraw.Draw(canvas)
    pen.text(
        (10, 10),
        RIGHTS + " | cropped and resized, Gaussian blur where marked",
        fill="black",
    )
    for i, (im, label, detail) in enumerate(rows):
        x, y = 8 + 240 * (i % 4), 40 + 280 * (i // 4)
        canvas.paste(padded(im), (x, y))
        pen.text((x, y + 229), label, fill="black")
        pen.text((x, y + 246), detail, fill="black")
    canvas.save(output / "failures.jpg", quality=92)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUT)
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=True)
    verify_archive()
    torch.set_num_threads(6)
    path = OUT / "policy.json"
    policy = json.loads(path.read_text())
    models = {
        name: Classifier(name, **settings)
        for name, settings in policy["models"].items()
    }
    images, y, groups = samples("test")
    cases = {
        "clean": images,
        "blur": [
            im.filter(ImageFilter.GaussianBlur(policy["blur_radius"])) for im in images
        ],
    }
    results = {}
    failures = []
    for name, model in models.items():
        model.predict(images[0])
        for condition, views in cases.items():
            predictions = [model.predict(im) for im in views]
            labels = np.array([NAMES.index(r.component) for r in predictions])
            conf = np.array([r.confidence for r in predictions])
            # Top-label ECE uses only correctness and maximum confidence.
            key = f"{name}_{condition}"
            results[key] = {
                "macro_f1": float(f1_score(y, labels, average="macro")),
                "recall": recall_score(y, labels, average=None).tolist(),
                "confusion": confusion_matrix(y, labels).tolist(),
                "p95_ms": float(np.percentile([r.elapsed_ms for r in predictions], 95)),
                "ece": calibration_error(conf, labels == y),
                **routing_summary(conf, labels == y, groups, model.threshold),
            }
            if name == policy["selected"]:
                for i in np.argsort(-conf[labels != y])[:8]:
                    index = np.flatnonzero(labels != y)[i]
                    r = predictions[index]
                    failures.append(
                        (
                            views[index],
                            f"{condition}   True: {NAMES[y[index]]}",
                            f"Pred: {r.component}   {r.confidence:.2%}   {r.route}",
                        )
                    )
            print(key, results[key], flush=True)
    gallery(output, failures)
    report = {
        "policy_sha256": digest(path),
        "class_order": NAMES,
        "test_groups": len(set(groups)),
        "results": results,
    }
    (output / "test_metrics.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
