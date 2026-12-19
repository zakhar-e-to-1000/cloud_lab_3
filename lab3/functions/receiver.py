"""Приймач: перевіряє ключ, валідує JSON і кладе повідомлення в SQS БЕЗ обробки."""
import base64
import json
import logging
import math
import os
import re
from datetime import datetime, timedelta

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from common import check_api_key, response

log = logging.getLogger()
log.setLevel(logging.INFO)

sqs = boto3.client("sqs")
QUEUE_URL = os.environ.get("QUEUE_URL", "")

SENSOR_TYPES = {"temperature", "humidity", "illuminance"}
SENSOR_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
MAX_BODY_BYTES = 8192


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def validate(payload) -> tuple[dict | None, list[str]]:
    """Повертає (очищене повідомлення, список помилок)."""
    if not isinstance(payload, dict):
        return None, ["body must be a JSON object"]
    errors: list[str] = []

    sensor_id = payload.get("sensor_id")
    if not isinstance(sensor_id, str) or not SENSOR_ID_RE.match(sensor_id):
        errors.append("sensor_id: required string, 1-64 chars [A-Za-z0-9_.:-]")

    sensor_type = payload.get("sensor_type")
    if sensor_type not in SENSOR_TYPES:
        errors.append(f"sensor_type: must be one of {sorted(SENSOR_TYPES)}")

    if not _is_number(payload.get("value")):
        errors.append("value: required finite number")

    unit = payload.get("unit")
    if not isinstance(unit, str) or not 1 <= len(unit) <= 16:
        errors.append("unit: required string, 1-16 chars")

    location = payload.get("location")
    lat = lon = None
    if not isinstance(location, dict):
        errors.append("location: required object {lat, lon}")
    else:
        lat, lon = location.get("lat"), location.get("lon")
        if not _is_number(lat) or not -90 <= lat <= 90:
            errors.append("location.lat: number in [-90, 90]")
        if not _is_number(lon) or not -180 <= lon <= 180:
            errors.append("location.lon: number in [-180, 180]")

    measured_at = payload.get("measured_at")
    measured_iso = None
    if not isinstance(measured_at, str):
        errors.append("measured_at: required ISO 8601 string in UTC")
    else:
        try:
            ts = datetime.fromisoformat(measured_at)
            if ts.tzinfo is None or ts.utcoffset() != timedelta(0):
                errors.append("measured_at: must be in UTC (suffix Z or +00:00)")
            else:
                measured_iso = ts.isoformat()
        except ValueError:
            errors.append("measured_at: not a valid ISO 8601 timestamp")

    if errors:
        return None, errors
    return {
        "sensor_id": sensor_id,
        "sensor_type": sensor_type,
        "value": payload["value"],
        "unit": unit,
        "location": {"lat": lat, "lon": lon},
        "measured_at": measured_iso,
    }, []


def handler(event, context):
    if not check_api_key(event):
        return response(401, {"error": "invalid or missing x-api-key"})

    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        try:
            body = base64.b64decode(body).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return response(400, {"error": "validation_failed", "details": ["body is not valid UTF-8"]})
    if len(body.encode()) > MAX_BODY_BYTES:
        return response(400, {"error": "validation_failed", "details": ["body too large (max 8 KB)"]})

    try:
        payload = json.loads(body)
    except ValueError:
        return response(400, {"error": "validation_failed", "details": ["body is not valid JSON"]})

    message, errors = validate(payload)
    if errors:
        return response(400, {"error": "validation_failed", "details": errors})

    try:
        result = sqs.send_message(QueueUrl=QUEUE_URL, MessageBody=json.dumps(message))
    except (ClientError, BotoCoreError):
        log.exception("failed to enqueue")
        return response(502, {"error": "queue unavailable, retry later"})

    return response(202, {"message_id": result["MessageId"]})
