# Лабораторна 3: IoT-конвеєр на serverless (AWS)

Емулятор датчиків → **API Gateway (HTTP API)** → **Lambda-приймач** → **SQS** → **Lambda-обробник** →
**RDS PostgreSQL** ← **Lambda «історія»** ← `GET /sensors/{id}/history`.

**Публічна адреса приймача:** `terraform output ingest_url` (формат `https://<api-id>.execute-api.eu-central-1.amazonaws.com/ingest`).
Ключ доступу: `terraform output -raw api_key`.

```
emulator/    емулятор (Dockerfile, README, local_receiver.py для перевірки без хмари)
functions/   receiver.py, processor.py, history.py, db.py, common.py
terraform/   уся інфраструктура (VPC без інтернету, RDS, SQS+DLQ, Lambda, API Gateway, IAM)
docs/        ARCHITECTURE.md, INGEST.md, PROCESSING.md, DATA.md
```

Запуск — див. [`docs/RUNBOOK.md`](docs/RUNBOOK.md). Бюджет — `../budget` (передумова з лаб. 1).
