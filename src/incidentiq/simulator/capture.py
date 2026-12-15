"""Record development-only model responses ahead of offline replay."""

import base64
import hashlib
import io
import json
from typing import Any

import numpy as np
import torch
from PIL import Image, ImageFilter

from incidentiq.vision.manifest import verify_archive
from incidentiq.vision.model import OUT, samples
from incidentiq.vision.predict import Classifier

CACHE = OUT / "predictions.json"


def sharpness(image: Image.Image) -> float:
    a = np.asarray(image.convert("L"), dtype=float)
    delta = 4 * a[1:-1, 1:-1] - a[:-2, 1:-1] - a[2:, 1:-1] - a[1:-1, 2:] - a[1:-1, :-2]
    return round(float(delta.var()), 3)


def thumbnail(image: Image.Image) -> str:
    view = image.copy()
    view.thumbnail((120, 96))
    buf = io.BytesIO()
    view.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()


def main() -> None:
    verify_archive()
    torch.set_num_threads(6)
    model = Classifier.selected()
    policy = json.loads((OUT / "policy.json").read_text())
    checksum = policy["models"][policy["selected"]]["checksum"]
    if CACHE.exists():
        previous = json.loads(CACHE.read_text())
        if (previous["checkpoint"], previous["threshold"], previous["temperature"]) == (
            checksum,
            model.threshold,
            model.temperature,
        ):
            print("Reusing recorded validation predictions")
            return
    images, _, _ = samples("validation")
    model.predict(images[0])
    entries: dict[str, dict[str, dict[str, Any]]] = {}
    for image in images:
        key = hashlib.sha256(str(image.size).encode() + image.tobytes()).hexdigest()
        entries[key] = {}
        for radius in (0, 3, 5):
            view = image.filter(ImageFilter.GaussianBlur(radius)) if radius else image
            result = model.predict(view)
            entries[key][str(radius)] = {
                "prediction": result.component,
                "score": result.confidence,
                "latency_ms": round(result.elapsed_ms, 3),
                "sharpness": sharpness(view),
                "jpeg": thumbnail(view),
            }
    CACHE.write_text(
        json.dumps(
            {
                "version": model.version,
                "checkpoint": checksum,
                "threshold": model.threshold,
                "temperature": model.temperature,
                "entries": entries,
            }
        )
    )
    for variant in ("0", "3", "5"):
        print(
            variant,
            len(entries),
            sum(v[variant]["score"] < model.threshold for v in entries.values()),
            np.median([v[variant]["latency_ms"] for v in entries.values()]),
        )


if __name__ == "__main__":
    main()
