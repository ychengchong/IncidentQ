"""Compile an offline retrieval index for a bounded set of MCP search topics."""

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

from sklearn.feature_extraction.text import HashingVectorizer  # type: ignore[import-untyped]

ROOT = Path("artifacts/investigation")
TOPICS = {
    "blur": "sharpness focus blur paired image",
    "threshold": "threshold cutoff config scores",
    "timeout": "timeout deadline worker trace",
    "healthy": "normal operation steady traffic",
    "unknown": "incomplete missing evidence conflict",
    "general": "review queue inspection scores",
}
# Reviewed against healthy training telemetry only, no evaluation or injected cases.
PRIOR = {
    "S1000": "Load alternated between 8 and 32 requests. No reviews or deadlines missed. Check coverage before diagnosing sparse intervals.",
    "S1001": "Healthy shift with 20 requests per window. No reviews or timeouts. Typical window p95 was 23.6 ms.",
    "S1004": "Traffic varied between 16 and 24 requests without any errors or reviews. Check paired samples and configuration before acting.",
}


def books() -> dict[str, str]:
    return {
        p.stem: p.read_text(encoding="utf8").strip()
        for p in sorted(Path("runbooks").glob("*_v1.md"))
    }


def fingerprint() -> str:
    return hashlib.sha256(
        json.dumps([books(), PRIOR, TOPICS], sort_keys=True).encode()
    ).hexdigest()


def rank(rows: list[dict[str, Any]]) -> dict[str, list[str]]:
    lexical = [
        r["id"] for r in sorted(rows, key=lambda r: -r["lexical"]) if r["lexical"] > 0
    ]
    dense = [r["id"] for r in sorted(rows, key=lambda r: r["distance"])]
    fused = {
        key: sum(
            1 / (61 + ranking.index(key))
            for ranking in (lexical, dense)
            if key in ranking
        )
        for key in dense
    }
    return {"text": lexical, "hybrid": sorted(fused, key=lambda key: -fused[key])}


def compile_index(queries: list[str]) -> list[dict[str, list[str]]]:
    docs = books() | PRIOR
    vectorizer = HashingVectorizer(
        analyzer="char_wb", ngram_range=(3, 5), n_features=512, alternate_sign=False
    )

    def encode(s: str) -> list[float]:
        return vectorizer.transform([s]).toarray()[0].tolist()

    payload = {
        "docs": [[key, body, encode(body)] for key, body in docs.items()],
        "queries": [
            [" | ".join(re.findall("[a-z]+", q.lower())), encode(q)] for q in queries
        ],
    }
    result = subprocess.run(
        ["node", "web/retrieval.mjs"],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        timeout=90,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr[-1500:])
    return [rank(rows) for rows in json.loads(result.stdout)]


def search(topic: str, prior: bool = False) -> list[dict[str, str]]:
    index = json.loads((ROOT / "index.json").read_text())
    if index["hash"] != fingerprint():
        raise ValueError("Corpus changed. Freeze the retrieval index again.")
    collection = PRIOR if prior else books()
    return [
        {"id": key, "text": collection[key][:550]}
        for key in index["topics"][topic]
        if key in collection
    ][:3]
