"""Емулятор IoT-датчиків: температура, вологість, освітленість.

Кожен датчик надсилає вимірювання окремим HTTP POST із власною частотою (20-100 мс).
Конфігурація - змінні середовища (або файл .env поруч із програмою), див. .env.example.
"""
import asyncio
import logging
import os
import random
import signal
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

log = logging.getLogger("emulator")


def load_dotenv(path: str = ".env") -> None:
    """Мінімальний читач .env (змінні, що вже задані в середовищі, не перезаписуються)."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def env_interval(name: str, default: int) -> int:
    value = int(os.getenv(name, str(default)))
    if not 20 <= value <= 100:
        sys.exit(f"{name}={value}: інтервал має бути в діапазоні 20..100 мс")
    return value


@dataclass
class Sensor:
    sensor_id: str
    sensor_type: str
    unit: str
    lat: float
    lon: float
    interval_ms: int
    value: float          # поточне значення (випадкове блукання)
    low: float            # межі нормальних значень
    high: float
    step: float           # максимальний крок блукання
    spike: float          # розмір аномального стрибка
    fault: float          # значення «несправного датчика» (поза допустимим діапазоном)

    def next_payload(self, anomaly_probability: float) -> dict:
        self.value = min(self.high, max(self.low, self.value + random.uniform(-self.step, self.step)))
        value = self.value
        if random.random() < anomaly_probability:
            value = self.fault if random.random() < 0.5 else self.value + random.choice([-1, 1]) * self.spike
        return {
            "sensor_id": self.sensor_id,
            "sensor_type": self.sensor_type,
            "value": round(value, 2),
            "unit": self.unit,
            "location": {"lat": self.lat, "lon": self.lon},
            "measured_at": datetime.now(timezone.utc).isoformat(),
        }


class Stats:
    def __init__(self) -> None:
        self.sent = 0
        self.errors = 0
        self.error_samples = 0


async def send(client: httpx.AsyncClient, sem: asyncio.Semaphore, url: str, headers: dict,
               payload: dict, stats: Stats) -> None:
    async with sem:
        try:
            resp = await client.post(url, json=payload, headers=headers)
            if resp.status_code == 202:
                stats.sent += 1
            else:
                stats.errors += 1
                if stats.error_samples < 5:  # не засмічуємо журнал однаковими помилками
                    stats.error_samples += 1
                    log.warning("HTTP %s: %s", resp.status_code, resp.text[:200])
        except httpx.HTTPError as exc:
            stats.errors += 1
            if stats.error_samples < 5:
                stats.error_samples += 1
                log.warning("request failed: %r", exc)


async def run_sensor(sensor: Sensor, client, sem, url, headers, stats, stop: asyncio.Event,
                     anomaly_probability: float, tasks: set) -> None:
    interval = sensor.interval_ms / 1000
    next_t = time.monotonic()
    while not stop.is_set():
        payload = sensor.next_payload(anomaly_probability)
        task = asyncio.create_task(send(client, sem, url, headers, payload, stats))
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        next_t += interval
        delay = next_t - time.monotonic()
        if delay > 1:            # сильно відстали (пауза мережі) - не робимо «залпу»
            next_t = time.monotonic()
            delay = 0
        try:
            await asyncio.wait_for(stop.wait(), timeout=max(delay, 0))
        except asyncio.TimeoutError:
            pass


async def reporter(stats: Stats, stop: asyncio.Event, every: float) -> None:
    last_sent = last_err = 0
    last_t = time.monotonic()
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=every)
        except asyncio.TimeoutError:
            pass
        if stop.is_set():
            break
        now = time.monotonic()
        log.info("sent=%d errors=%d (+%d/+%d за %.0f с)", stats.sent, stats.errors,
                 stats.sent - last_sent, stats.errors - last_err, now - last_t)
        last_sent, last_err, last_t = stats.sent, stats.errors, now


async def main() -> None:
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)   # інакше httpx логує кожен запит

    url = os.environ.get("ENDPOINT_URL") or sys.exit("Задайте ENDPOINT_URL")
    api_key = os.environ.get("API_KEY") or sys.exit("Задайте API_KEY")
    duration = int(os.getenv("DURATION_SECONDS", "300"))        # 0 = працювати до Ctrl+C
    anomaly_p = float(os.getenv("ANOMALY_PROBABILITY", "0.005"))
    log_every = float(os.getenv("LOG_INTERVAL_SECONDS", "5"))

    sensors = [
        Sensor("temp-001", "temperature", "C", 49.8397, 24.0297,
               env_interval("TEMPERATURE_INTERVAL_MS", 20), 20.0, 15.0, 28.0, 0.15, 12.0, 85.0),
        Sensor("hum-001", "humidity", "%", 49.8400, 24.0300,
               env_interval("HUMIDITY_INTERVAL_MS", 50), 55.0, 35.0, 80.0, 0.4, 30.0, 120.0),
        Sensor("lux-001", "illuminance", "lx", 49.8402, 24.0305,
               env_interval("ILLUMINANCE_INTERVAL_MS", 100), 500.0, 100.0, 900.0, 15.0, 40000.0, 150000.0),
    ]
    log.info("start: url=%s duration=%ss intervals=%s", url, duration or "inf",
             {s.sensor_id: s.interval_ms for s in sensors})

    stats, stop, tasks = Stats(), asyncio.Event(), set()
    sem = asyncio.Semaphore(int(os.getenv("MAX_IN_FLIGHT", "200")))
    headers = {"x-api-key": api_key, "content-type": "application/json"}

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:   # Windows: SIGINT обробляє KeyboardInterrupt нижче
            pass

    timeout = httpx.Timeout(float(os.getenv("REQUEST_TIMEOUT_SECONDS", "5")))
    limits = httpx.Limits(max_connections=100, max_keepalive_connections=50)
    async with httpx.AsyncClient(timeout=timeout, limits=limits) as client:
        workers = [asyncio.create_task(run_sensor(s, client, sem, url, headers, stats, stop,
                                                  anomaly_p, tasks)) for s in sensors]
        workers.append(asyncio.create_task(reporter(stats, stop, log_every)))
        try:
            if duration > 0:
                await asyncio.wait_for(stop.wait(), timeout=duration)
            else:
                await stop.wait()
        except (asyncio.TimeoutError, asyncio.CancelledError):
            pass
        finally:
            stop.set()
            await asyncio.gather(*workers, return_exceptions=True)
            if tasks:
                await asyncio.gather(*list(tasks), return_exceptions=True)
    log.info("FINAL sent=%d errors=%d", stats.sent, stats.errors)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Зупинено користувачем", file=sys.stderr)
