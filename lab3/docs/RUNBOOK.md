# Інструкція запуску: лабораторна 3 (Windows + PowerShell)

Час: ~1 год (RDS створюється ~10 хв). Вартість: у межах Free Tier практично нуль; база коштує, якщо забути
`terraform destroy`. Усе, що потрібно для лаб. 3: AWS-акаунт, бюджет, Terraform, Python. **Docker не обов'язковий**
(лише якщо захочете запускати емулятор у контейнері).

## 0. Інструменти

| Інструмент | Перевірка |
|---|---|
| [AWS CLI v2](https://aws.amazon.com/cli/) | `aws --version` |
| [Terraform ≥ 1.6](https://developer.hashicorp.com/terraform/install) | `terraform -version` |
| Python 3.12+ **у PATH** (Terraform через нього збирає пакет з psycopg для Lambda) | `python --version` |
| Git | `git --version` |

Якщо `python` відкриває Microsoft Store: Параметри → Застосунки → Додаткові параметри застосунків → вимкніть
аліаси для python.exe. Оновіть pip: `python -m pip install -U pip`.

## 1. Акаунт AWS (одноразово, вручну)

1. На root-акаунті ввімкніть **MFA**.
2. Root → Account → **IAM User and Role Access to Billing Information → Activate**.
3. IAM → Users → користувач `lab-admin` з політикою `AdministratorAccess` → створіть Access key (CLI).
   Працюйте лише від нього, не від root.
4. `aws configure` (ключі, регіон `eu-central-1`, формат `json`), перевірка: `aws sts get-caller-identity`.

## 2. Репозиторій

Створіть порожній репозиторій на GitHub і запуште проєкт:
```powershell
git init -b main ; git add . ; git commit -m "Lab 3"
git remote add origin https://github.com/<логін>/<репозиторій>.git ; git push -u origin main
```

## 3. Бюджет (з лабораторної 1; робиться першим)

```powershell
cd budget
copy terraform.tfvars.example terraform.tfvars    # впишіть свій email і ліміт у USD
terraform init ; terraform apply
cd ..
```
Якщо бюджет із лаб. 1 уже є в акаунті, цей крок пропустіть.

## 4. Перевірка емулятора локально (без хмари)

```powershell
cd lab3\emulator
python -m venv .venv ; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
python local_receiver.py            # термінал 1
python emulator.py                  # термінал 2 (DURATION_SECONDS=300 у .env; для швидкої перевірки поставте 10)
```
У журналі емулятора кожні 5 с: `sent=… errors=…`; у кінці `FINAL sent=… errors=…`.

## 5. Розгортання в хмарі

```powershell
cd ..\terraform                      # тобто lab3\terraform
terraform init
terraform apply                      # yes; ~10 хв
terraform output ingest_url
terraform output -raw api_key
```
Terraform сам збере Lambda-layer з `psycopg` (pip під Linux) і запакує `functions/`. Папку `lab3/terraform/build/` не видаляйте.

## 6. Ручна перевірка приймача

```powershell
$base = terraform output -raw api_base_url
$key  = terraform output -raw api_key
@'
{"sensor_id":"temp-001","sensor_type":"temperature","value":21.5,"unit":"C","location":{"lat":49.84,"lon":24.03},"measured_at":"2026-12-19T12:00:00Z"}
'@ | Set-Content -Encoding ascii body.json
curl.exe -i -X POST "$base/ingest" -H "x-api-key: $key" -H "content-type: application/json" --data "@body.json"
```
Очікувано: `202` + `message_id`. Без заголовка ключа: `401`. Із зіпсованим тілом (наприклад, `"sensor_type":"x"`): `400` з описом.

## 7. Запуск емулятора проти хмари (5-10 хв)

```powershell
cd ..\emulator ; .\.venv\Scripts\Activate.ps1    # якщо ще не активоване
$env:ENDPOINT_URL = (terraform -chdir=..\terraform output -raw ingest_url)
$env:API_KEY      = (terraform -chdir=..\terraform output -raw api_key)
$env:DURATION_SECONDS = "300"
python emulator.py
```
(Змінні середовища мають пріоритет над `.env`.) Через Docker: `docker build -t sensor-emulator .` і
`docker run --rm -e ENDPOINT_URL=$env:ENDPOINT_URL -e API_KEY=$env:API_KEY sensor-emulator`.

## 8. Що показувати на захисті

Відкрийте другий термінал у `lab3\terraform` (`$base`, `$key` як у п. 6):

```powershell
# 1) журнал обробки в реальному часі (під час роботи емулятора)
aws logs tail /aws/lambda/lab3-processor --follow --region eu-central-1

# 2) наповнення бази: кількість вимірювань і аномалій по типах датчиків
curl.exe -s "$base/stats" -H "x-api-key: $key"

# 3) історія датчика (новіші першими)
curl.exe -s "$base/sensors/temp-001/history?limit=5" -H "x-api-key: $key"
curl.exe -s "$base/sensors/hum-001/history?from=2026-12-19T00:00:00Z&to=2026-12-31T00:00:00Z&limit=3" -H "x-api-key: $key"
```
Підставте актуальні дати для `from`/`to` (формат із `Z`). Прямого доступу до бази немає (приватна підмережа), тому наповнення показуємо через `/stats` та історію.

Опційно, повідомлення, яке функція не зможе обробити: надішліть валідне для приймача, але з невідомою одиницею
(`"unit":"X"`). Обробник кине помилку, після 3 спроб (≈ 9 хв, бо visibility timeout 180 с) повідомлення опиниться в DLQ:
```powershell
aws sqs get-queue-attributes --queue-url (terraform output -raw dlq_url) --attribute-names ApproximateNumberOfMessages --region eu-central-1
```
Решта потоку в цей час обробляється нормально (`batchItemFailures` повертає лише невдалі повідомлення).

## 9. Видалення (обов'язково після захисту)

```powershell
cd lab3\terraform
terraform destroy                    # yes; Lambda у VPC звільняють мережеві інтерфейси до ~20 хв
```
Якщо destroy зупинився на підмережах/security group, зачекайте кілька хвилин і повторіть команду.
Перевірте в консолі (eu-central-1): RDS, Lambda, SQS, API Gateway, VPC порожні. Бюджет можна лишити
(або `cd budget ; terraform destroy`).

## Типові проблеми

| Симптом | Рішення |
|---|---|
| `python` не знайдено в `local-exec` | додайте Python у PATH, відкрийте новий PowerShell |
| `pip` не знаходить wheel для `manylinux2014_x86_64` | `python -m pip install -U pip`, повторіть `terraform apply` |
| `terraform apply`: немає каталогу `build/layer` | не видаляйте `build/`; якщо видалили: `terraform apply -replace=null_resource.layer` |
| Емулятор: `401` | неправильний `API_KEY` (`terraform output -raw api_key`) |
| Емулятор: `400` | перевірте формат полів, див. `lab3/docs/INGEST.md` |
| `/history` порожній `[]` | неправильний `sensor_id` (`temp-001`, `hum-001`, `lux-001`) або обробка ще не завершилась |
| Перший виклик `/history` повільний (кілька секунд) | холодний старт Lambda у VPC з підключенням до БД |
