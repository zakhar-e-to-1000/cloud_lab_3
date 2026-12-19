"""Підключення до PostgreSQL з lambda.

Одне з'єднання на екземпляр функції створюється при холодному старті й повторно
використовується між викликами (змінна модуля живе, поки живе execution environment).
"""
import logging
import os

import psycopg
from psycopg.rows import dict_row

log = logging.getLogger(__name__)
_conn = None

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS measurements (
        sensor_id         text             NOT NULL,
        measured_at       timestamptz      NOT NULL,
        sensor_type       text             NOT NULL
                          CHECK (sensor_type IN ('temperature', 'humidity', 'illuminance')),
        value             double precision NOT NULL,
        unit              text             NOT NULL,
        normalized_value  double precision NOT NULL,
        normalized_unit   text             NOT NULL,
        lat               double precision NOT NULL,
        lon               double precision NOT NULL,
        delta_prev        double precision,
        is_anomaly        boolean          NOT NULL DEFAULT false,
        anomaly_reasons   text[]           NOT NULL DEFAULT '{}',
        message_id        text             NOT NULL,
        received_at       timestamptz      NOT NULL,
        processed_at      timestamptz      NOT NULL DEFAULT now(),
        PRIMARY KEY (sensor_id, measured_at)
    )""",
    """CREATE INDEX IF NOT EXISTS idx_measurements_type_time
       ON measurements (sensor_type, measured_at DESC)""",
]


def _ensure_schema(conn) -> None:
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(7001)")  # паралельні cold start не конфліктують
        for statement in SCHEMA:
            conn.execute(statement)


def get_conn():
    global _conn
    if _conn is None or _conn.closed or _conn.broken:
        _conn = psycopg.connect(
            host=os.environ["DB_HOST"],
            port=os.environ.get("DB_PORT", "5432"),
            dbname=os.environ["DB_NAME"],
            user=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"],
            sslmode="require",
            connect_timeout=5,
            autocommit=True,          # транзакції - явно через conn.transaction()
            row_factory=dict_row,
        )
        _ensure_schema(_conn)
        log.info("new database connection")
    return _conn


def reset_conn() -> None:
    global _conn
    try:
        if _conn is not None:
            _conn.close()
    except Exception:  # noqa: BLE001
        pass
    _conn = None
