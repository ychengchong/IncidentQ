"""Initialize the local simulator using only portable, pre-recorded inputs."""

import asyncio
import gzip
import hashlib
import json
import sys
from pathlib import Path

from incidentiq.investigation.demo import build as reports
from incidentiq.investigation.retrieval import ROOT, fingerprint
from incidentiq.policy.controller import CACHE, setup
from incidentiq.simulator.build import build

FIXTURES = Path("fixtures")
CHECKSUM = "097567fb2433aaaca813c4850cbd5281d78af44ff196f127c18c2b76f73b01b5"


def install() -> dict[str, object]:
    raw = gzip.decompress((FIXTURES / "predictions.json.gz").read_bytes())
    if hashlib.sha256(raw).hexdigest() != CHECKSUM or (
        CACHE.exists() and CACHE.read_bytes() != raw
    ):
        raise ValueError("Different prediction cache. Use a separate checkout.")
    recordings = json.loads((FIXTURES / "recordings.json").read_text())
    index = ROOT / "index.json"
    if recordings["index"]["hash"] != fingerprint() or (
        index.exists() and json.loads(index.read_text())["hash"] != fingerprint()
    ):
        raise ValueError("Retrieval corpus mismatch")
    ROOT.mkdir(parents=True, exist_ok=True)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    if not CACHE.exists():
        CACHE.write_bytes(raw)
    if not index.exists():
        index.write_text(json.dumps(recordings["index"]))
    return dict(recordings["tapes"])


def main() -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    tapes = install()
    build(61)
    asyncio.run(reports(False, 61, tapes=tapes))
    setup()


if __name__ == "__main__":
    main()
