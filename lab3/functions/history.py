"""GET /sensors/{sensor_id}/history?from=&to=&limit=  і  GET /stats"""
import logging
from datetime import datetime, timezone

from common import check_api_key, response
from db import get_conn, reset_conn

log = logging.getLogger()
log.setLevel(logging.INFO)

DEFAULT_LIMIT, MAX_LIMIT = 100, 1000


def _parse_ts(value: str) -> datetime:
    # у query string "+" перетворюється на пробіл, тож повертаємо його назад
    ts = datetime.fromisoformat(value.strip().replace(" ", "+"))
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def _history(event):
    sensor_id = event["pathParameters"]["sensor_id"]
    qs = event.get("queryStringParameters") or {}
    errors, ts_from, ts_to, limit = [], None, None, DEFAULT_LIMIT

    for name in ("from", "to"):
        if name in qs:
            try:
                parsed = _parse_ts(qs[name])
                ts_from, ts_to = (parsed, ts_to) if name == "from" else (ts_from, parsed)
            except ValueError:
                errors.append(f"{name}: not a valid ISO 8601 timestamp")
    if "limit" in qs:
        try:
            limit = int(qs["limit"])
            if not 1 <= limit <= MAX_LIMIT:
                raise ValueError
        except ValueError:
            errors.append(f"limit: integer in [1, {MAX_LIMIT}]")
    if ts_from and ts_to and ts_from > ts_to:
        errors.append("from must not be later than to")
    if errors:
        return response(400, {"error": "validation_failed", "details": errors})

    sql, params = "SELECT * FROM measurements WHERE sensor_id = %s", [sensor_id]
    if ts_from:
        sql, params = sql + " AND measured_at >= %s", params + [ts_from]
    if ts_to:
        sql, params = sql + " AND measured_at <= %s", params + [ts_to]
    sql += " ORDER BY measured_at DESC LIMIT %s"          # зворотний хронологічний порядок
    params.append(limit)

    rows = get_conn().execute(sql, params).fetchall()
    return response(200, [{
        "sensor_id": r["sensor_id"],
        "sensor_type": r["sensor_type"],
        "value": r["value"],
        "unit": r["unit"],
        "normalized_value": r["normalized_value"],
        "normalized_unit": r["normalized_unit"],
        "location": {"lat": r["lat"], "lon": r["lon"]},
        "measured_at": r["measured_at"].astimezone(timezone.utc).isoformat(),
        "delta_prev": r["delta_prev"],
        "is_anomaly": r["is_anomaly"],
        "anomaly_reasons": r["anomaly_reasons"],
    } for r in rows])


def _stats():
    rows = get_conn().execute(
        """SELECT sensor_type, count(*) AS total, count(*) FILTER (WHERE is_anomaly) AS anomalies,
                  min(measured_at) AS first_at, max(measured_at) AS last_at
           FROM measurements GROUP BY sensor_type ORDER BY sensor_type""").fetchall()
    return response(200, rows)


def handler(event, context):
    if not check_api_key(event):
        return response(401, {"error": "invalid or missing x-api-key"})
    try:
        if event.get("rawPath", "").endswith("/stats"):
            return _stats()
        return _history(event)
    except Exception:  # noqa: BLE001
        log.exception("history failed")
        reset_conn()
        return response(500, {"error": "internal error"})
