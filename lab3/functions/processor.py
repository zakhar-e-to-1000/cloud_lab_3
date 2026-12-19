"""Обробник черги (диспетчер): розгалужує обробку за sensor_type і пише результат у PostgreSQL."""
import json
import logging
from datetime import datetime

import psycopg

from db import get_conn, reset_conn

log = logging.getLogger()
log.setLevel(logging.INFO)


def _temperature_to_celsius(value: float, unit: str) -> float:
    u = unit.strip().upper().replace("°", "")
    if u in ("C", "CELSIUS"):
        return value
    if u in ("F", "FAHRENHEIT"):
        return (value - 32.0) * 5.0 / 9.0
    if u in ("K", "KELVIN"):
        return value - 273.15
    raise ValueError(f"unsupported temperature unit: {unit!r}")


def _identity(expected: str):
    def convert(value: float, unit: str) -> float:
        if unit.strip().lower() != expected:
            raise ValueError(f"unsupported unit {unit!r}, expected {expected!r}")
        return value
    return convert


# Правила обробки для кожного типу датчика
RULES = {
    "temperature": {"convert": _temperature_to_celsius, "unit": "C", "min": -50.0, "max": 60.0, "max_delta": 5.0},
    "humidity": {"convert": _identity("%"), "unit": "%", "min": 0.0, "max": 100.0, "max_delta": 15.0},
    "illuminance": {"convert": _identity("lx"), "unit": "lx", "min": 0.0, "max": 120000.0, "max_delta": 20000.0},
}

PREV_SQL = """SELECT normalized_value FROM measurements
              WHERE sensor_id = %s AND measured_at < %s AND NOT is_anomaly
              ORDER BY measured_at DESC LIMIT 1"""

INSERT_SQL = """INSERT INTO measurements
    (sensor_id, measured_at, sensor_type, value, unit, normalized_value, normalized_unit,
     lat, lon, delta_prev, is_anomaly, anomaly_reasons, message_id, received_at)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
    ON CONFLICT (sensor_id, measured_at) DO NOTHING"""   # ідемпотентність


def process(conn, msg: dict, message_id: str) -> str:
    rules = RULES[msg["sensor_type"]]                       # невідомий тип -> KeyError -> retry -> DLQ
    normalized = rules["convert"](float(msg["value"]), msg["unit"])   # перерахунок одиниць
    measured_at = datetime.fromisoformat(msg["measured_at"])

    reasons = []
    if not rules["min"] <= normalized <= rules["max"]:      # перевірка діапазону
        reasons.append("out_of_range")

    with conn.transaction():
        prev = conn.execute(PREV_SQL, (msg["sensor_id"], measured_at)).fetchone()
        delta = None if prev is None else normalized - prev["normalized_value"]
        if delta is not None and abs(delta) > rules["max_delta"]:   # відхилення від попереднього
            reasons.append("spike")
        cur = conn.execute(INSERT_SQL, (
            msg["sensor_id"], measured_at, msg["sensor_type"], msg["value"], msg["unit"],
            normalized, rules["unit"], msg["location"]["lat"], msg["location"]["lon"],
            delta, bool(reasons), reasons, message_id,
        ))
    return "stored" if cur.rowcount == 1 else "duplicate"


def handler(event, context):
    failures, stored, duplicates = [], 0, 0
    for record in event["Records"]:
        try:
            conn = get_conn()
            outcome = process(conn, json.loads(record["body"]), record["messageId"])
            if outcome == "stored":
                stored += 1
            else:
                duplicates += 1
        except psycopg.OperationalError:
            log.exception("database connection problem, message will be retried")
            reset_conn()
            failures.append({"itemIdentifier": record["messageId"]})
        except Exception:  # noqa: BLE001
            log.exception("failed to process message %s: %s", record["messageId"], record.get("body", "")[:300])
            failures.append({"itemIdentifier": record["messageId"]})
    log.info(json.dumps({"batch": len(event["Records"]), "stored": stored,
                         "duplicates": duplicates, "failed": len(failures)}))
    # Лише невдалі повідомлення повертаються в чергу; решта батчу вважається оброблена
    return {"batchItemFailures": failures}
