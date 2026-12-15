"""Fit pilot models using only training and validation data."""

import json
import random

import numpy as np
import torch
from PIL import Image
from sklearn.metrics import f1_score  # type: ignore[import-untyped]
from sklearn.svm import LinearSVC  # type: ignore[import-untyped]
from torch import nn
from torchvision import transforms  # type: ignore[import-untyped]

from .manifest import verify_archive
from .model import (
    FILL,
    NORMALIZE,
    OUT,
    digest,
    network,
    padded,
    samples,
    shape_features,
)

SEED = 61
BATCH = 32
AUGMENT = transforms.Compose(
    [
        transforms.RandomRotation(8, fill=FILL),
        transforms.ColorJitter(brightness=0.1, contrast=0.1),
    ]
)


@torch.no_grad()
def cache(
    block: nn.Module, images: list[Image.Image], augment: bool = False
) -> torch.Tensor:
    batches = []
    for start in range(0, len(images), BATCH):
        views = [padded(im) for im in images[start : start + BATCH]]
        if augment:
            views = [AUGMENT(im) for im in views]
        batches.append(block(torch.stack([NORMALIZE(im) for im in views])))
    return torch.cat(batches)


@torch.no_grad()
def forward_batches(block: nn.Module, x: torch.Tensor) -> torch.Tensor:
    return torch.cat([block(batch) for batch in x.split(BATCH)])


def fit(
    net: nn.Module,
    features: torch.Tensor,
    labels: torch.Tensor,
    val: torch.Tensor,
    truth: np.ndarray,
    tune: bool,
) -> list[float]:
    layer, pool, head = list(net.children())[-3:]
    tail = nn.Sequential(layer, pool, nn.Flatten(1), head)
    if tune:
        layer.requires_grad_(True)
        optimizer = torch.optim.AdamW(
            [
                {"params": head.parameters(), "lr": 0.001},
                {"params": layer.parameters(), "lr": 0.0001},
            ]
        )
        name = "tuned"
    else:
        body = tail[:-1]
        features = forward_batches(body, features)
        val = forward_batches(body, val)
        tail = nn.Sequential(head)
        optimizer = torch.optim.AdamW(head.parameters(), lr=0.001)
        name = "frozen"
    path = OUT / f"{name}.pt"
    history: list[float] = []
    for epoch in range(5 if tune else 10):
        tail.train()
        for indices in torch.randperm(len(labels)).split(BATCH):
            optimizer.zero_grad(set_to_none=True)
            loss = nn.functional.cross_entropy(tail(features[indices]), labels[indices])
            loss.backward()
            optimizer.step()
        scores = forward_batches(tail.eval(), val)
        f1 = float(f1_score(truth, scores.argmax(1).numpy(), average="macro"))
        if not history or f1 > max(history):
            torch.save(net.state_dict(), path)
        history.append(f1)
        print(name, epoch + 1, f1, flush=True)
    net.load_state_dict(torch.load(path, weights_only=True))
    return history


def main() -> None:
    verify_archive()
    torch.set_num_threads(6)
    torch.manual_seed(SEED)
    random.seed(SEED)
    np.random.seed(SEED)
    images, y, groups = samples("train")
    val, truth, held = samples("validation")
    if set(groups) & set(held):
        raise ValueError("Overlapping development groups")
    net = network(pretrained=True)
    net.requires_grad_(False)
    blocks = list(net.children())
    blocks[-1].requires_grad_(True)
    prefix = nn.Sequential(*blocks[:-3]).eval()
    print("Caching clean and augmented training views", flush=True)
    x = torch.cat([cache(prefix, images), cache(prefix, images, True)])
    v = cache(prefix, val)
    labels = torch.from_numpy(np.tile(y, 2)).long()
    history = {}
    for tune in (False, True):
        history["tuned" if tune else "frozen"] = fit(net, x, labels, v, truth, tune)
    svm = LinearSVC(class_weight="balanced", random_state=SEED, max_iter=5000)
    svm.fit(np.stack([shape_features(im) for im in images]), y)
    np.savez(OUT / "hog.npz", coef=svm.coef_, bias=svm.intercept_)
    history["hog"] = [
        float(
            f1_score(
                truth,
                svm.predict(np.stack([shape_features(im) for im in val])),
                average="macro",
            )
        )
    ]
    record = {
        "seed": SEED,
        "validation_macro_f1": history,
        "checksums": {
            file: digest(OUT / file) for file in ("frozen.pt", "tuned.pt", "hog.npz")
        },
    }
    (OUT / "training.json").write_text(json.dumps(record, indent=2))
    print(record)


if __name__ == "__main__":
    main()
