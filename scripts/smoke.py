"""Read-only checks for the Compose, forwarded kind or native loopback stack."""

import json
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8061"


def fetch(path: str, post: bool = False) -> bytes:
    with urlopen(
        Request(BASE + path, data=b"" if post else None), timeout=35
    ) as response:
        return response.read()


def main() -> None:
    for attempt in range(90):
        try:
            if json.loads(fetch("/readyz"))["status"] == "ready":
                break
        except (URLError, TimeoutError):
            pass
        time.sleep(2)
    else:
        raise RuntimeError("Readiness timed out")
    assert b"root" in fetch("/")
    assert b"Introduce a fault" in fetch("/demo/")
    assert json.loads(fetch("/v1/incidents/R612"))["alerts"] == [170]
    assert len(json.loads(fetch("/replay.json"))["runs"]) == 4
    expected = json.loads(fetch("/investigations.json"))["runs"]["R612"]["report"]
    replay = json.loads(fetch("/v1/incidents/R612/investigations", True))
    assert replay["report"] == expected and expected["cause"] == "input_blur"
    assert "search_runbooks" in replay["tools"]
    metrics = fetch("/metrics")
    assert b"incidentiq_replay_alerted_shifts 3.0" in metrics
    assert b"incidentq_tool_seconds_count" in metrics and b"R612" not in metrics
    print(
        "Ready, UI, replay, detection, recorded MCP investigation and bounded metrics OK"
    )


if __name__ == "__main__":
    main()
