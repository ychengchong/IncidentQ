"""Local kind only. Never apply to the user's current kubectl context."""

import argparse
import json
import secrets
import subprocess
import sys


def execute(*args: str, payload: str | None = None) -> None:
    subprocess.run(args, input=payload, text=True, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "step", choices=["create", "load", "deploy", "verify", "open", "delete"]
    )
    step = parser.parse_args().step
    cluster = "incidentq"
    k = ("kubectl", "--context", "kind-" + cluster, "-n", cluster)
    if step in {"create", "delete"}:
        execute("kind", step, "cluster", "--name", cluster)
    elif step == "load":
        execute("docker", "compose", "build", "api", "web")
        execute(
            "kind",
            "load",
            "docker-image",
            "incidentq-api:local",
            "incidentq-web:local",
            "--name",
            cluster,
        )
    elif step == "deploy":
        execute(*k, "apply", "-f", "infrastructure/kubernetes/namespace.yaml")
        if not subprocess.check_output(
            [*k, "get", "secret", "credentials", "--ignore-not-found", "-o", "name"]
        ).strip():
            template = {
                "apiVersion": "v1",
                "kind": "Secret",
                "metadata": {"name": "credentials"},
                "stringData": {"postgres": secrets.token_urlsafe(32)},
            }
            execute(*k, "create", "-f", "-", payload=json.dumps(template))
        execute(*k, "apply", "-f", "infrastructure/kubernetes/local.yaml")
        for name in ["worker", "api", "web"]:
            execute(*k, "rollout", "restart", "deployment/" + name)
    elif step == "open":
        execute(
            *k, "port-forward", "service/web", "8061:8080", "--address", "127.0.0.1"
        )
    else:
        for name in ["db", "worker", "api", "web"]:
            execute(*k, "rollout", "status", "deployment/" + name, "--timeout=300s")
        proxy = subprocess.Popen(
            [*k, "port-forward", "service/web", "8061:8080", "--address", "127.0.0.1"]
        )
        try:
            execute(sys.executable, "scripts/smoke.py")
            if proxy.poll() is not None:
                raise RuntimeError("Port forwarding failed")
        finally:
            proxy.terminate()
            proxy.wait()


if __name__ == "__main__":
    main()
