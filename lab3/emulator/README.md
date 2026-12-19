# Емулятор датчиків

Три датчики (температура `temp-001`, вологість `hum-001`, освітленість `lux-001`), кожен зі своєю
частотою надсилання 20-100 мс. Кожне вимірювання - окремий `POST` з JSON
(`sensor_id`, `sensor_type`, `value`, `unit`, `location{lat,lon}`, `measured_at`). Раз на 5 с в журнал
пишеться кількість надісланих повідомлень і помилок; в кінці - підсумок `FINAL`.

## Конфігурація (змінні середовища або файл `.env`)

| Змінна | Значення за замовчуванням | Опис |
|---|---|---|
| `ENDPOINT_URL` | - (обов'язкова) | адреса приймача, напр. `https://xxxx.execute-api.eu-central-1.amazonaws.com/ingest` |
| `API_KEY` | - (обов'язкова) | ключ доступу (заголовок `x-api-key`) |
| `TEMPERATURE_INTERVAL_MS` | 20 | інтервал датчика температури, 20..100 |
| `HUMIDITY_INTERVAL_MS` | 50 | інтервал датчика вологості, 20..100 |
| `ILLUMINANCE_INTERVAL_MS` | 100 | інтервал датчика освітленості, 20..100 |
| `DURATION_SECONDS` | 300 | скільки працювати (0 = до Ctrl+C) |
| `ANOMALY_PROBABILITY` | 0.005 | частка аномальних вимірювань |

## Запуск локально (Windows PowerShell)

```powershell
cd lab3\emulator
python -m venv .venv ; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env

# термінал 1: локальний приймач
python local_receiver.py
# термінал 2: емулятор (ENDPOINT_URL/API_KEY уже в .env)
python emulator.py
```

## Запуск у Docker

```powershell
docker build -t sensor-emulator .
# проти локального приймача на хості:
docker run --rm -e ENDPOINT_URL=http://host.docker.internal:8080/ingest -e API_KEY=local-test-key sensor-emulator
# проти хмари:
docker run --rm --env-file .env sensor-emulator
```

Для демонстрації запускайте на 5-10 хвилин (`DURATION_SECONDS=300..600`).
