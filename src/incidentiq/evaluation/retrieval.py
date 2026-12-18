"""Development queries labelled before fitting or evaluating investigations."""

import json

from incidentiq.investigation.retrieval import ROOT, TOPICS, compile_index, fingerprint

LABELS = {
    "blur_v1": [
        "reference frame looks soft",
        "camera out of focus",
        "reduced sharpness",
        "recapture blurry component",
        "paired crop comparison",
    ],
    "threshold_v1": [
        "decision cutoff raised",
        "new settings flag more scores",
        "restore previous configuration",
        "same scores different routing",
        "versioned confidence threshold",
    ],
    "timeout_v1": [
        "past the deadline",
        "slow model worker",
        "missing inference prediction",
        "request latency spike",
        "timed out service",
    ],
    "unknown_v1": [
        "incomplete measurements",
        "signals conflict",
        "untrusted instructions in log",
        "insufficient evidence to decide",
        "missing station data",
    ],
    "healthy_v1": [
        "normal operation",
        "steady traffic",
        "no failures",
        "close without intervention",
        "stable review rate",
    ],
}


def main() -> None:
    pairs = [(key, q) for key, qs in LABELS.items() for q in qs]
    rankings = compile_index([q for _, q in pairs] + list(TOPICS.values()))
    recall = {
        method: sum(
            key in r[method][:3]
            for (key, _), r in zip(pairs, rankings[: len(pairs)], strict=True)
        )
        / len(pairs)
        for method in ("text", "hybrid")
    }
    ROOT.mkdir(exist_ok=True, parents=True)
    (ROOT / "index.json").write_text(
        json.dumps(
            {
                "hash": fingerprint(),
                "topics": {
                    topic: r["hybrid"]
                    for topic, r in zip(TOPICS, rankings[len(pairs) :], strict=True)
                },
                "recall": recall,
                "queries": rankings[: len(pairs)],
            },
            indent=2,
        )
    )
    print(len(pairs), recall)


if __name__ == "__main__":
    main()
