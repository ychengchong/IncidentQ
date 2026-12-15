import re
from pathlib import Path

import pytest

from incidentiq import check

ROOT = Path(__file__).resolve().parents[1]


def test_base_environment() -> None:
    check.main(["base"])


def test_unknown_profile() -> None:
    with pytest.raises(SystemExit, match="2"):
        check.main(["unknown"])


def test_local_links() -> None:
    for page in [*ROOT.glob("*.md"), *ROOT.glob("docs/*.md")]:
        for link in re.findall(r"\]\(([^)]+)\)", page.read_text(encoding="utf-8")):
            path = link.split("#")[0]
            if path and "://" not in path:
                assert (page.parent / path).is_file(), (page, link)
