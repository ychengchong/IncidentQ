"""Read the Mendeley ElectroCom61 v2 ZIP without extracting it."""

import ast
import csv
import hashlib
import io
import json
import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageDraw

ARCHIVE = Path("data/raw/electrocom61-v2/source.zip")
OUTPUT = Path("data/processed/electrocom61-v2")
SHA256 = "4126bd257c47f4933c7227eea47a29d0a3b6ab1028bec1050a72637f9910202f"
RIGHTS = "Faiyaz et al., ElectroCom61 v2, doi:10.17632/6scy6h8sjz.2, CC BY 4.0"
Box = tuple[int, int, int, int]


@dataclass(frozen=True)
class Photo:
    path: str
    source: str
    digest: str
    phash: int
    size: tuple[int, int]
    objects: list[tuple[int, Box]]


def parse_box(line: str, size: tuple[int, int], classes: int) -> tuple[int, Box]:
    label, *fields = line.split()
    cls = int(label)
    x, y, w, h = map(float, fields)
    if not (
        0 <= cls < classes
        and 0 < w <= 1
        and 0 < h <= 1
        and w / 2 - 1e-9 <= x <= 1 - w / 2 + 1e-9
        and h / 2 - 1e-9 <= y <= 1 - h / 2 + 1e-9
    ):
        raise ValueError("Invalid class or out-of-frame box")
    width, height = size
    # Half-open bounds with a fixed four-pixel margin.
    return cls, (
        max(0, math.floor(round((x - w / 2) * width, 8)) - 4),
        max(0, math.floor(round((y - h / 2) * height, 8)) - 4),
        min(width, math.ceil(round((x + w / 2) * width, 8)) + 4),
        min(height, math.ceil(round((y + h / 2) * height, 8)) + 4),
    )


def perceptual_hash(image: Image.Image) -> int:
    pixels = np.asarray(
        image.convert("L").resize((32, 32), Image.Resampling.LANCZOS), dtype=float
    )
    basis = np.cos(np.pi / 32 * np.outer(np.arange(8), np.arange(32) + 0.5))
    basis[0] /= np.sqrt(2)
    low = basis @ pixels @ basis.T
    return int.from_bytes(np.packbits(low > np.median(low)))


def class_names(z: ZipFile) -> list[str]:
    (config,) = [p for p in z.namelist() if p.endswith("/data.yaml")]
    # This release uses a single-line quoted list, valid as a Python literal.
    lines = z.read(config).decode().splitlines()
    (names,) = [
        ast.literal_eval(s.removeprefix("names: ").strip())
        for s in lines
        if s.startswith("names: ")
    ]
    if (
        "nc: 61" not in lines
        or len(names) != 61
        or len(set(names)) != 61
        or not all(isinstance(n, str) for n in names)
    ):
        raise ValueError("Unexpected v2 class map")
    return names


def read_photos(z: ZipFile, classes: int, excluded: list[str]) -> list[Photo]:
    files = z.namelist()
    images = sorted(p for p in files if p.endswith(".jpg"))
    labels = [p.replace("/images/", "/labels/")[:-4] + ".txt" for p in images]
    if (
        not images
        or len(files) != len(set(files))
        or set(labels) != {p for p in files if "/labels/" in p}
    ):
        raise ValueError("Missing, duplicated or unpaired archive members")
    photos = []
    seen: dict[str, str] = {}
    for path, label in zip(images, labels, strict=True):
        data = z.read(path)
        with Image.open(io.BytesIO(data)) as image:
            size = image.size
            phash = perceptual_hash(image)
        digest = hashlib.sha256(data).hexdigest()
        objects = []
        for number, line in enumerate(z.read(label).decode().splitlines(), 1):
            try:
                objects.append(parse_box(line, size, classes))
            except ValueError:
                excluded.append(f"{label}:{number} invalid annotation {line!r}")
        if digest in seen:
            excluded.append(f"{path} duplicates {seen[digest]}")
            continue
        if not objects:
            excluded.append(f"{path} no valid boxes")
            continue
        seen[digest] = path
        source = re.split(r"_jpg\.rf\.", PurePosixPath(path).name, flags=re.IGNORECASE)[
            0
        ]
        photos.append(Photo(path, source, digest, phash, size, objects))
    return photos


def near_pairs(photos: list[Photo]) -> list[tuple[Photo, Photo, int]]:
    pairs = []
    for i, a in enumerate(photos):
        for b in photos[:i]:
            distance = (a.phash ^ b.phash).bit_count()
            if distance <= 8:
                pairs.append((a, b, distance))
    return pairs


def sheet(
    z: ZipFile, tiles: Sequence[tuple[Photo, Box | None, str]], cols: int, path: Path
) -> None:
    canvas = Image.new(
        "RGB", (cols * 180, 36 + math.ceil(len(tiles) / cols) * 154), "white"
    )
    draw = ImageDraw.Draw(canvas)
    draw.text((6, 8), RIGHTS + " | resized samples", fill="black")
    for i, (photo, box, title) in enumerate(tiles):
        with Image.open(io.BytesIO(z.read(photo.path))) as image:
            tile = image.crop(box) if box else image.copy()
            tile.thumbnail((174, 128))
            x, y = i % cols * 180, 36 + i // cols * 154
            canvas.paste(
                tile, (x + (180 - tile.width) // 2, y + (128 - tile.height) // 2)
            )
            draw.text((x + 5, y + 130), title, fill="black")
    canvas.save(path)


def audit(
    z: ZipFile, output: Path
) -> tuple[list[Photo], list[str], list[tuple[Photo, Photo, int]]]:
    names = class_names(z)
    excluded: list[str] = []
    photos = read_photos(z, len(names), excluded)
    (metadata,) = [p for p in z.namelist() if p.endswith("/Metadata_ElectroCom61.csv")]
    rows = list(csv.DictReader(z.read(metadata).decode().splitlines()))
    known = {Path(r["IMAGE_NAME"]).stem.lower() for r in rows}
    counts = Counter(c for p in photos for c, _ in p.objects)
    pairs = near_pairs(photos)
    report = {
        "sha256": SHA256,
        "rights": RIGHTS,
        "photos": len(photos),
        "boxes": counts.total(),
        "dimensions": Counter(str(p.size) for p in photos),
        "metadata_rows": len(rows),
        "missing_metadata": [p.source for p in photos if p.source.lower() not in known],
        "excluded": excluded,
        "classes": {n: counts[i] for i, n in enumerate(names)},
        "near_pairs": [(a.source, b.source, d) for a, b, d in pairs],
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "audit.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    if pairs:
        sheet(
            z,
            [
                (p, None, f"Pair {i + 1}   distance {d}")
                for i, (a, b, d) in enumerate(pairs)
                for p in (a, b)
            ],
            6,
            output / "pairs.jpg",
        )
    if len(photos) != 2121 or len(counts) != 61 or excluded:
        raise ValueError("Unexpected v2 contents. Review audit.json before splitting.")
    return photos, names, pairs


def verify_archive() -> None:
    with ARCHIVE.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SHA256:
            raise ValueError("Expected the verified Mendeley v2 Download All ZIP")


if __name__ == "__main__":
    verify_archive()
    with ZipFile(ARCHIVE) as archive:
        photos, names, pairs = audit(archive, OUTPUT)
        print(len(photos), "photos,", len(pairs), "candidate pairs")
