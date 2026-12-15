"""Offline installation checks for the documented dependency profiles."""

import argparse
import sys
from importlib import import_module

BASE = ("pydantic", "pydantic_settings")
VISION = ("PIL", "skimage", "numpy", "pandas", "sklearn", "matplotlib")
SERVICES = (
    "fastapi",
    "uvicorn",
    "sqlalchemy",
    "psycopg",
    "alembic",
    "langgraph",
    "langgraph.checkpoint.postgres",
    "langchain_openai",
    "openai",
    "mcp",
    "pgvector",
    "opentelemetry.sdk",
    "opentelemetry.exporter.otlp.proto.http.trace_exporter",
    "opentelemetry.instrumentation.fastapi",
    "prometheus_client",
    "langfuse",
)


def check_vision() -> None:
    torch = import_module("torch")
    models = import_module("torchvision.models")
    model = models.resnet18(weights=None).eval()
    with torch.inference_mode():
        scores = model(torch.zeros(1, 3, 224, 224))
    if scores.shape != (1, 1000) or not torch.isfinite(scores).all():
        raise RuntimeError("Invalid ResNet-18 output")
    print("CPU forward pass OK")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("base", "vision", "all"))
    profile = parser.parse_args(argv).profile
    if sys.version_info[:2] != (3, 12) or sys.maxsize <= 2**32:
        parser.error("IncidentIQ requires 64-bit Python 3.12")

    modules: tuple[str, ...] = BASE
    if profile != "base":
        modules += VISION
    if profile == "all":
        modules += SERVICES
    for module in modules:
        import_module(module)
    if profile != "base":
        check_vision()
    print(f"{profile} imports OK")


if __name__ == "__main__":
    main()
