"""Assign whole capture groups before rendering any component crops."""

import csv
import hashlib
import itertools
import json
import random
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile

from .manifest import ARCHIVE, OUTPUT, RIGHTS, Photo, audit, sheet, verify_archive

PILOT = (0, 7, 32, 53, 56)
SPLITS = ("train", "validation", "test")


def capture_groups(
    photos: list[Photo], pairs: list[tuple[Photo, Photo, int]]
) -> dict[str, str]:
    parents = {p.source: p.source for p in photos}

    def root(key: str) -> str:
        while parents[key] != key:
            key = parents[key]
        return key

    def join(a: str, b: str) -> None:
        a, b = sorted((root(a), root(b)))
        parents[b] = a

    timed = []
    untimed = []
    for p in photos:
        digits = re.sub(r"\D", "", p.source)
        if len(digits) < 14:
            untimed.append(p.source)
        else:
            timed.append((datetime.strptime(digits[:14], "%Y%m%d%H%M%S"), p.source))
    timed.sort()
    for (start, a), (end, b) in itertools.pairwise(timed):
        if (end - start).total_seconds() <= 90:
            join(a, b)
    for source in untimed:
        join(untimed[0], source)
    for left, right, _ in pairs:
        join(left.source, right.source)
    return {k: root(k) for k in parents}


def assign(photos: list[Photo], groups: dict[str, str]) -> dict[str, str]:
    """Search seeded whole-group assignments using counts only."""
    counts: dict[str, Counter[int]] = defaultdict(Counter)
    for p in photos:
        bucket = counts[groups[p.source]]
        bucket[-1] += 1
        bucket.update(c for c, _ in p.objects)
    keys = sorted(counts)
    totals = Counter(c for p in photos for c, _ in p.objects)
    totals[-1] = len(photos)
    for c in PILOT:
        if sum(counts[k][c] > 0 for k in keys) < 3:
            raise ValueError(f"Insufficient independent groups for class {c}")
    rng = random.Random(61)
    n = max(1, round(0.15 * len(keys)))
    best = float("inf")
    result: dict[str, str] = {}
    for _ in range(5000):
        rng.shuffle(keys)
        parts = (keys[2 * n :], keys[:n], keys[n : 2 * n])
        error = 0.0
        for part, target in zip(parts, (0.7, 0.15, 0.15), strict=True):
            for c in (-1, *PILOT):
                amount = sum(counts[k][c] for k in part)
                if not amount:
                    error = float("inf")
                    break
                error += (5 if c == -1 else 1) * (amount / totals[c] - target) ** 2
        if error < best:
            best = error
            result = {k: s for part, s in zip(parts, SPLITS, strict=True) for k in part}
    if not result:
        raise ValueError("No feasible grouped pilot split found")
    return result


def export(
    z: ZipFile,
    photos: list[Photo],
    names: list[str],
    groups: dict[str, str],
    allocation: dict[str, str],
    output: Path,
) -> None:
    summary = {}
    for split in SPLITS:
        subset = [p for p in photos if allocation[groups[p.source]] == split]
        path = output / f"{split}.csv"
        with path.open("w", newline="", encoding="utf8") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "split",
                    "group",
                    "source",
                    "member",
                    "sha256",
                    "width",
                    "height",
                    "object_index",
                    "class_id",
                    "class_name",
                    "left",
                    "top",
                    "right",
                    "bottom",
                    "pilot",
                    "rights",
                ]
            )
            for p in subset:
                for i, (cls, box) in enumerate(p.objects):
                    writer.writerow(
                        [
                            split,
                            groups[p.source],
                            p.source,
                            p.path,
                            p.digest,
                            *p.size,
                            i,
                            cls,
                            names[cls],
                            *box,
                            int(cls in PILOT),
                            RIGHTS,
                        ]
                    )
        counts = Counter(c for p in subset for c, _ in p.objects)
        summary[split] = {
            "groups": len({groups[p.source] for p in subset}),
            "photos": len(subset),
            "boxes": counts.total(),
            "pilot": {names[c]: counts[c] for c in PILOT},
            "classes": {name: counts[c] for c, name in enumerate(names)},
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
        if split == "train":
            tiles = []
            for cls in PILOT:
                seen: set[str] = set()
                for p in subset:
                    group = groups[p.source]
                    if group in seen:
                        continue
                    for c, box in p.objects:
                        if c == cls:
                            seen.add(group)
                            tiles.append((p, box, names[c]))
                            break
                    if len(seen) == 5:
                        break
            sheet(z, tiles, 5, output / "contact.jpg")
    (output / "splits.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
    print(
        json.dumps(
            {
                s: {k: v for k, v in info.items() if k != "classes"}
                for s, info in summary.items()
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    verify_archive()
    with ZipFile(ARCHIVE) as archive:
        photos, names, pairs = audit(archive, OUTPUT)
        groups = capture_groups(photos, pairs)
        export(archive, photos, names, groups, assign(photos, groups), OUTPUT)
