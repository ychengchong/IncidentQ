"""Verify the optional Compose stack after a recorded investigation."""

import json
import time
from typing import Any
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen


def read(port: int, path: str, **params: str) -> dict[str, Any]:
    url = f"http://127.0.0.1:{port}{path}"
    if params:
        url += "?" + urlencode(params)
    with urlopen(url, timeout=10) as response:
        return dict(json.load(response))


def verify() -> None:
    dashboard = read(3000, "/api/dashboards/uid/incidentq")["dashboard"]
    panels = dashboard["panels"]
    if not panels or dashboard["title"] != "IncidentQ operations":
        raise ValueError("Grafana dashboard unavailable")
    for panel in panels:
        for target in panel["targets"]:
            result = read(9090, "/api/v1/query", query=target["expr"])
            if result["status"] != "success":
                raise ValueError(f"Invalid query in {panel['title']}")
    for query in (
        'up{job="incidentq"} == 1',
        "incidentiq_replay_alerted_shifts == 3",
        'incidentq_tool_seconds_count{tool="search_runbooks",result="ok"} > 0',
    ):
        if not read(9090, "/api/v1/query", query=query)["data"]["result"]:
            raise ValueError(f"Missing sample for {query}")
    traces = read(
        16686,
        "/api/traces",
        service="incidentq",
        lookback="15m",
        tags=json.dumps({"incident.id": "R612"}),
    )["data"]
    if not any(
        {"investigation.replay", "mcp.search_runbooks"}
        <= {span["operationName"] for span in item["spans"]}
        for item in traces
    ):
        raise ValueError("Missing R612 investigation trace in Jaeger")
    print(f"Grafana provisioned {len(panels)} panels. Prometheus and Jaeger verified.")


if __name__ == "__main__":
    for attempt in range(10):
        try:
            verify()
            break
        except (ValueError, URLError, TimeoutError):
            if attempt == 9:
                raise
            time.sleep(4)
