import hmac
import json
import os


def response(status: int, body) -> dict:
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(body, default=str),
    }


def check_api_key(event: dict) -> bool:
    """Порівняння ключа з постійним часом (захист від timing-атак)."""
    provided = (event.get("headers") or {}).get("x-api-key", "")
    expected = os.environ["INGEST_API_KEY"]
    return hmac.compare_digest(provided.encode(), expected.encode())
