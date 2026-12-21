"""Persist isolated simulator records and read time-bounded PostgreSQL views."""

import os
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import psycopg
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

from incidentiq.detection.rules import diagnose
from incidentiq.detection.windows import Window, alerts

from .local import PASSWORD, PORT

Row = dict[str, Any]
DB = psycopg.Connection[Row]


def connection_string() -> str:
    password = (
        Path(os.getenv("INCIDENTQ_PASSWORD_FILE", str(PASSWORD))).read_text().strip()
    )
    if not password:
        raise ValueError("Database password file is empty")
    return make_conninfo(
        host=os.getenv("PGHOST", "127.0.0.1"),
        port=int(os.getenv("PGPORT", str(PORT))),
        user=os.getenv("PGUSER", "incidentiq"),
        dbname=os.getenv("PGDATABASE", "postgres"),
        password=password,
        connect_timeout=3,
    )


def connect() -> DB:
    return psycopg.connect(
        connection_string(),
        row_factory=dict_row,
        options="-c timezone=UTC",
        connect_timeout=3,
    )


SCHEMA = """
CREATE TABLE IF NOT EXISTS shifts (
 id text PRIMARY KEY, start_at timestamptz NOT NULL, cutoff timestamptz NOT NULL,
 model text NOT NULL, checkpoint text NOT NULL);
CREATE TABLE IF NOT EXISTS crops (ref text PRIMARY KEY, jpeg text NOT NULL);
CREATE TABLE IF NOT EXISTS inspections (
 run_id text REFERENCES shifts(id), trace_id text PRIMARY KEY, ts timestamptz NOT NULL,
 bucket int NOT NULL, prediction text, score float8, crop text REFERENCES crops(ref),
 reference text REFERENCES crops(ref), sharpness float8, reference_sharpness float8,
 latency_ms float8, threshold float8, config int, route text NOT NULL, backlog int NOT NULL, status text NOT NULL);
CREATE INDEX IF NOT EXISTS run_time ON inspections(run_id,ts);
CREATE OR REPLACE VIEW visible_inspections AS
 SELECT i.*,s.model FROM inspections i JOIN shifts s ON i.run_id=s.id
 WHERE i.ts >= s.start_at AND i.ts < s.cutoff;
CREATE OR REPLACE VIEW window_stats AS
 SELECT run_id, bucket, count(*) AS total, count(*) FILTER(WHERE route='review') AS reviews,
 avg((route='review')::int)::float8 AS rate,
 (array_agg(backlog ORDER BY ts DESC))[1] AS backlog,
 percentile_cont(.5) WITHIN GROUP(ORDER BY latency_ms) FILTER(WHERE status='ok') AS median_ms,
 percentile_cont(.95) WITHIN GROUP(ORDER BY latency_ms) FILTER(WHERE status='ok') AS p95_ms
 FROM visible_inspections GROUP BY run_id,bucket;
CREATE OR REPLACE VIEW daily_stats AS
 SELECT run_id,model,(ts AT TIME ZONE 'UTC')::date AS day,count(*) AS throughput,
 avg((route='review')::int)::float8 AS rate,avg((status!='ok')::int)::float8 AS error_rate,
 percentile_cont(.5) WITHIN GROUP(ORDER BY latency_ms) FILTER(WHERE status='ok') AS median_ms,
 percentile_cont(.95) WITHIN GROUP(ORDER BY latency_ms) FILTER(WHERE status='ok') AS p95_ms
 FROM visible_inspections GROUP BY run_id,model,day;
"""


def save(db: DB, crops: dict[str, str], runs: list[Row]) -> None:
    db.execute(SCHEMA)
    with db.cursor() as cur:
        cur.executemany(
            "INSERT INTO crops VALUES(%s,%s) ON CONFLICT DO NOTHING",
            list(crops.items()),
        )
        for run in runs:
            cur.execute(
                "INSERT INTO shifts VALUES(%(id)s,%(start)s,%(cutoff)s,%(model)s,%(checkpoint)s) ON CONFLICT DO NOTHING RETURNING id",
                run,
            )
            if cur.fetchone() is None:
                existing = read_run(db, run["id"])
                if (
                    existing is None
                    or existing["checkpoint"] != run["checkpoint"]
                    or any(
                        {k: r[k] for k in expected} != expected
                        for r, expected in zip(
                            db.execute(
                                "SELECT * FROM inspections WHERE run_id=%s ORDER BY ts",
                                (run["id"],),
                            ),
                            run["rows"],
                            strict=True,
                        )
                    )
                ):
                    raise ValueError("Existing run differs. Use another seed.")
                continue
            cur.executemany(
                """INSERT INTO inspections VALUES(
              %(run_id)s,%(trace_id)s,%(ts)s,%(bucket)s,%(prediction)s,%(score)s,%(crop)s,%(reference)s,
              %(sharpness)s,%(reference_sharpness)s,%(latency_ms)s,%(threshold)s,%(config)s,%(route)s,%(backlog)s,%(status)s)""",
                run["rows"],
            )


def read_run(db: DB, run_id: str) -> Row | None:
    run = db.execute("SELECT * FROM shifts WHERE id=%s", (run_id,)).fetchone()
    if run is None:
        return None
    by_window: dict[int, list[Row]] = defaultdict(list)
    for row in db.execute(
        "SELECT * FROM visible_inspections WHERE run_id=%s ORDER BY ts", (run_id,)
    ):
        by_window[row["bucket"]].append(row)
    windows = list(
        db.execute(
            "SELECT * FROM window_stats WHERE run_id=%s ORDER BY bucket", (run_id,)
        )
    )
    for window in windows:
        b = window["bucket"]
        records = by_window[b]
        prior = [r for i in range(min(b + 1, 12)) for r in by_window[i]]
        window.update(records=records, diagnosis=diagnose(records, prior))
    run["windows"] = windows
    # Frozen pilot review rule. Feed only complete, visible aggregate windows.
    complete = [
        w
        for w in windows
        if (w["bucket"] + 1) * 10 <= (run["cutoff"] - run["start_at"]).total_seconds()
    ]
    run["alerts"] = alerts(
        [Window(w["bucket"] * 10, w["total"], (w["rate"],)) for w in complete],
        np.array([w["rate"] for w in complete]),
        0.0,
    )
    run["stats"] = db.execute(
        "SELECT * FROM daily_stats WHERE run_id=%s", (run_id,)
    ).fetchone()
    return run


def evidence(db: DB, run_id: str, trace_id: str) -> Row | None:
    return db.execute(
        """SELECT i.*,c.jpeg,ref.jpeg AS reference_jpeg FROM visible_inspections i
        JOIN crops c ON c.ref=i.crop JOIN crops ref ON ref.ref=i.reference
        WHERE run_id=%s AND trace_id=%s""",
        (run_id, trace_id),
    ).fetchone()
