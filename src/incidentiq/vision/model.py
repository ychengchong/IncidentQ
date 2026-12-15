"""Shared preprocessing and pilot classifiers."""

import csv
import hashlib
import io
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import torch
from PIL import Image, ImageOps
from skimage.feature import hog
from torch import nn
from torchvision import transforms  # type: ignore[import-untyped]
from torchvision.models import resnet18  # type: ignore[import-untyped]

from .manifest import ARCHIVE, OUTPUT
from .split import PILOT

OUT = Path("artifacts/vision")
WEIGHTS = OUT / "resnet18-f37072fd.pth"
WEIGHT_HASH = "f37072fd47e89c5e827621c5baffa7500819f7896bbacec160b1a16c560e07ec"
HASHES = {
    "train": "05cdeab6c583265ae9451ba773c30592396b20dd754eaa0e96860cb564ebf894",
    "validation": "938e0326162238cfce7d65f0ad70304053c33f0840e73ad66ee19d84ec58a231",
    "test": "a855c00c1dd6957bdcf57147c416fb71f5d030c53f14918ccc42da388e05fff7",
}
NAMES = (
    "1-5-Volt-Battery",
    "BJT-Transistor",
    "IR-Sensor",
    "Soil-Moisture-Sensor",
    "Tact-Switch",
)
FILL = (124, 116, 104)
NORMALIZE = transforms.Compose(
    [
        transforms.ToTensor(),
        transforms.Normalize((0.485, 0.456, 0.406), (0.229, 0.224, 0.225)),
    ]
)


def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def samples(split: str) -> tuple[list[Image.Image], np.ndarray, list[str]]:
    path = OUTPUT / f"{split}.csv"
    if digest(path) != HASHES[split]:
        raise ValueError(f"Unexpected {split} manifest checksum")
    images = []
    labels = []
    groups = []
    with path.open(encoding="utf8") as f, ZipFile(ARCHIVE) as z:
        for r in csv.DictReader(f):
            if r["pilot"] != "1":
                continue
            idx = PILOT.index(int(r["class_id"]))
            if r["class_name"] != NAMES[idx] or r["split"] != split:
                raise ValueError("Pilot mapping mismatch")
            with Image.open(io.BytesIO(z.read(r["member"]))) as img:
                box = (int(r["left"]), int(r["top"]), int(r["right"]), int(r["bottom"]))
                images.append(img.crop(box).convert("RGB"))
            labels.append(idx)
            groups.append(r["group"])
    return images, np.array(labels), groups


def padded(image: Image.Image) -> Image.Image:
    return ImageOps.pad(
        image.convert("RGB"), (224, 224), method=Image.Resampling.BILINEAR, color=FILL
    )


def shape_features(image: Image.Image) -> np.ndarray:
    return hog(
        np.asarray(padded(image).convert("L")),
        orientations=9,
        pixels_per_cell=(16, 16),
        cells_per_block=(2, 2),
        block_norm="L2-Hys",
    )


def network(pretrained: bool = False) -> nn.Module:
    net = resnet18(weights=None)
    if pretrained:
        if digest(WEIGHTS) != WEIGHT_HASH:
            raise ValueError("Unexpected ResNet-18 weights")
        net.load_state_dict(torch.load(WEIGHTS, map_location="cpu", weights_only=True))
    net.fc = nn.Linear(net.fc.in_features, len(PILOT))
    return net.eval()
