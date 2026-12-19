# Приймання даних

## Схема повідомлення

`POST {api_base_url}/ingest`, заголовки `x-api-key: <ключ>`, `content-type: application/json`.

| Поле | Тип | Правила |
|---|---|---|
| `sensor_id` | string | 1-64 символи `[A-Za-z0-9_.:-]` |
| `sensor_type` | string | `temperature` \| `humidity` \| `illuminance` |
| `value` | number | скінченне число (не `NaN`/`Infinity`, не boolean) |
| `unit` | string | 1-16 символів: `C`/`F`/`K` для температури, `%` для вологості, `lx` для освітленості |
| `location` | object | `lat` ∈ [-90, 90], `lon` ∈ [-180, 180] |
| `measured_at` | string | ISO 8601 **в UTC** (`Z` або `+00:00`) |

Максимальний розмір тіла — 8 КБ.

## Приклад

```bash
curl -i -X POST "$API_URL/ingest" \
  -H "x-api-key: $API_KEY" -H "content-type: application/json" \
  -d '{"sensor_id":"temp-001","sensor_type":"temperature","value":21.5,"unit":"C",
       "location":{"lat":49.8397,"lon":24.0297},"measured_at":"2026-12-19T12:00:00Z"}'
```

Відповіді:

```
202 {"message_id": "b5f0c1e2-...."}
400 {"error":"validation_failed","details":["sensor_type: must be one of ['humidity', 'illuminance', 'temperature']"]}
401 {"error":"invalid or missing x-api-key"}
502 {"error":"queue unavailable, retry later"}
```

## Чому приймач не обробляє дані сам

1. **Швидкість і стійкість відповіді.** Приймач лише перевіряє і кладе в чергу (мілісекунди); датчик не
   чекає на базу і не отримує помилок, коли база повільна чи недоступна.
2. **Згладжування піків.** Черга приймає сплески, а обробник споживає їх у своєму темпі (максимум 5 паралельних
   виконань); якщо писати в базу напряму, сплеск вичерпає ліміт з'єднань до PostgreSQL.
3. **Надійність.** Прийняте повідомлення зберігається в черзі (до 4 днів), поки обробка не вдасться; невдалі потрапляють у DLQ, а не губляться.
4. **Розділення відповідальності.** Приймач має право лише `sqs:SendMessage` і не знає про базу; логіку обробки
   можна змінювати, не чіпаючи публічну частину.
