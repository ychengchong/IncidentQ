"""Run a separate loopback-only PostgreSQL cluster for the simulator."""

import argparse
import os
import secrets
import shutil
import subprocess
from pathlib import Path

ROOT = Path("artifacts/postgres").resolve()
DATA = ROOT / "cluster"
PASSWORD = ROOT / "password"
PORT = 55461


def binary(name: str) -> str:
    return shutil.which(name) or str(
        Path(os.environ.get("PG_BIN", r"C:\Program Files\PostgreSQL\18\bin"))
        / f"{name}.exe"
    )


def start() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    if not DATA.exists():
        if not PASSWORD.exists():
            PASSWORD.write_text(secrets.token_hex(32))
            PASSWORD.chmod(0o600)
        subprocess.run(
            [
                binary("initdb"),
                "-D",
                str(DATA),
                "-U",
                "incidentiq",
                "-A",
                "scram-sha-256",
                f"--pwfile={PASSWORD}",
                "-E",
                "UTF8",
                "--locale=C",
            ],
            check=True,
        )
    ctl = [binary("pg_ctl"), "-D", str(DATA)]
    if subprocess.run([*ctl, "status"], capture_output=True, check=False).returncode:
        subprocess.run(
            [
                *ctl,
                "-l",
                str(ROOT / "postgres.log"),
                "-o",
                # All clients use TCP. Linux runners cannot write /var/run/postgresql.
                f"-h 127.0.0.1 -p {PORT} -c unix_socket_directories=",
                "-w",
                "start",
            ],
            check=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "stop"))
    if parser.parse_args().action == "start":
        start()
    else:
        subprocess.run([binary("pg_ctl"), "-D", str(DATA), "-w", "stop"], check=True)
