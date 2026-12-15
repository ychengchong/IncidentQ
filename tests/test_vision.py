import csv
import io
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

pytest.importorskip("PIL")
pytest.importorskip("numpy")
from PIL import Image

from incidentiq.vision.manifest import (
    ARCHIVE,
    Photo,
    audit,
    near_pairs,
    parse_box,
    read_photos,
    verify_archive,
)
from incidentiq.vision.split import PILOT, SPLITS, assign, capture_groups, export


@pytest.mark.parametrize(
    "line",
    [
        "61 .5 .5 .1 .1",
        "-1 .5 .5 .1 .1",
        "0 nan .5 .1 .2",
        "0 .2 .5 .5 .1",
        "1 .5 .5 0 .2",
        "0 .1 .2",
    ],
)
def test_bad_annotation(line: str) -> None:
    with pytest.raises(ValueError):
        parse_box(line, (100, 80), 61)


def test_synthetic_archive() -> None:
    data = io.BytesIO()
    Image.new("RGB", (100, 80), "red").save(data, "JPEG")
    with ZipFile(io.BytesIO(), "w") as z:
        z.writestr("train/images/a.jpg", data.getvalue())
        with pytest.raises(ValueError, match="unpaired"):
            read_photos(z, 61, [])
        z.writestr("train/labels/a.txt", "2 .5 .5 .5 .5\ninvalid")
        z.writestr("valid/images/b.jpg", data.getvalue())
        z.writestr("valid/labels/b.txt", "2 .5 .5 .5 .5")
        errors: list[str] = []
        photos = read_photos(z, 61, errors)
        assert len(photos) == 1 and photos[0].objects == [(2, (21, 16, 79, 64))]
        assert "invalid annotation" in errors[0] and "duplicates" in errors[1]
    assert parse_box("0 .5 .5 1 1", (100, 80), 61) == (0, (0, 0, 100, 80))


def test_transitive_groups_and_scarce_classes() -> None:
    photos = [
        Photo(s, s, s, h, (10, 10), [(0, (0, 0, 10, 10))])
        for s, h in [
            ("IMG_20240219_113620", 0),
            ("IMG20240219113750", 65535),
            ("IMG20240220120000", 65534),
            ("IMG_0001", 2**40 - 1),
            ("IMG_0002", 2**55 - 1),
        ]
    ]
    groups = capture_groups(photos, near_pairs(photos))
    assert len(set(groups.values())) == 2
    assert groups[photos[0].source] == groups[photos[2].source]
    with pytest.raises(ValueError, match="Insufficient"):
        assign(photos, groups)


@pytest.mark.skipif(not ARCHIVE.exists(), reason="Local ElectroCom61 v2 ZIP required")
def test_release_split(tmp_path: Path) -> None:
    verify_archive()
    with ZipFile(ARCHIVE) as z:
        photos, names, pairs = audit(z, tmp_path)
        groups = capture_groups(photos, pairs)
        assert len(pairs) == 25 and all(
            groups[a.source] == groups[b.source] for a, b, _ in pairs
        )
        allocation = assign(photos, groups)
        export(z, photos, names, groups, allocation, tmp_path)
    owners: dict[tuple[str, str], str] = {}
    total = 0
    for split in SPLITS:
        with (tmp_path / f"{split}.csv").open(encoding="utf8") as f:
            rows = list(csv.DictReader(f))
        total += len(rows)
        assert {int(r["class_id"]) for r in rows if r["pilot"] == "1"} == set(PILOT)
        for row in rows:
            for key in ("group", "source", "sha256"):
                assert owners.setdefault((key, row[key]), split) == split
            assert 0 <= int(row["left"]) < int(row["right"]) <= 640
            assert 0 <= int(row["top"]) < int(row["bottom"]) <= 640
    assert total == 12937
    summary = json.loads((tmp_path / "splits.json").read_text())
    assert [summary[s]["photos"] for s in SPLITS] == [1486, 319, 316]
    with Image.open(tmp_path / "contact.jpg") as contact:
        contact.verify()
