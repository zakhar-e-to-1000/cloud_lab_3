"""Локальний приймач для перевірки емулятора без хмари. Запуск: python local_receiver.py"""
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API_KEY = os.getenv("API_KEY", "local-test-key")
REQUIRED = {"sensor_id", "sensor_type", "value", "unit", "location", "measured_at"}
count = 0
started = time.time()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # без шуму на кожен запит
        pass

    def _reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        global count
        raw = self.rfile.read(int(self.headers.get("content-length", 0)))
        if self.headers.get("x-api-key") != API_KEY:
            return self._reply(401, {"error": "invalid x-api-key"})
        try:
            missing = REQUIRED - set(json.loads(raw))
        except (ValueError, TypeError):
            return self._reply(400, {"error": "invalid JSON"})
        if missing:
            return self._reply(400, {"error": f"missing fields: {sorted(missing)}"})
        count += 1
        if count % 500 == 0:
            print(f"received {count} messages, {count / (time.time() - started):.0f} msg/s")
        self._reply(202, {"message_id": str(count)})


if __name__ == "__main__":
    print(f"Local receiver on http://0.0.0.0:8080/ingest  (x-api-key={API_KEY})")
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
