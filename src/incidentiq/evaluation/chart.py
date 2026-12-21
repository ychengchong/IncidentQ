"""Render the public aggregate report without access to private labels."""

import json
from pathlib import Path

import matplotlib.pyplot as plt


def main() -> None:
    data = json.loads(Path("docs/benchmark.json").read_text())["release_replay"]
    ink = "#142941"
    teal = "#006d64"
    rust = "#ae3e21"
    fig, (first, second) = plt.subplots(
        1, 2, figsize=(12, 4.2), gridspec_kw={"width_ratios": [1, 1.18]}
    )
    fig.subplots_adjust(left=0.155, right=0.97, bottom=0.19, top=0.74, wspace=0.54)
    fig.text(
        0.035,
        0.895,
        "When can the station identify a fault?",
        fontsize=19,
        weight="bold",
        color=ink,
    )
    methods = data["diagnosis"]
    rows = [
        ("Rules", "rules"),
        ("Fixed RAG", "rag"),
        ("Fixed summary", "summary"),
        ("LangGraph", "graph"),
    ]
    first.set_title(
        "60 seconds after injection", loc="left", color=ink, pad=14, weight="bold"
    )
    second.set_title(
        "At the first alert + up to 20 seconds",
        loc="left",
        color=ink,
        pad=14,
        weight="bold",
    )
    result = data["first_alert_rules"]
    for ax, names, values, limit in [
        (first, [k for k, _ in rows], [methods[m]["correct"] for _, m in rows], 75),
        (
            second,
            ["Correct", "Abstained", "Missed alert"],
            [result["correct"], result["abstentions"], data["detection"]["fn"]],
            75,
        ),
    ]:
        for i, value in enumerate(values):
            color = teal if ax is first or i == 0 else rust
            ax.barh(i, limit, color="#edf2f5", height=0.58)
            ax.barh(i, value, color=color, height=0.58)
            ax.text(
                value + 1.5,
                i,
                str(value),
                va="center",
                weight="bold",
                color=ink,
                fontsize=12,
            )
        ax.set_yticks(range(len(names)), names, fontsize=11, color=ink)
        ax.set_xlim(0, 85)
        ax.invert_yaxis()
        ax.set_xticks([])
        ax.tick_params(length=0, pad=8)
        ax.spines[:].set_visible(False)
    fig.text(
        0.035,
        0.065,
        "75 injected faults per method. The first-alert evaluation uses rules only and ends at diagnosis.",
        color="#50657b",
        fontsize=11,
    )
    fig.savefig("docs/assets/benchmark.png", dpi=150)


if __name__ == "__main__":
    main()
