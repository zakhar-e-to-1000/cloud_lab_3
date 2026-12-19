locals {
  functions_dir = "${path.module}/../functions"
  build_dir     = "${path.module}/build"
}

# Ключ доступу до приймача генерується Terraform (у репозиторії його немає)
resource "random_password" "api_key" {
  length  = 40
  special = false
}

# psycopg[binary] збираємо під Linux (x86_64) навіть на Windows: pip бере готові manylinux-wheel
resource "null_resource" "layer" {
  triggers = {
    requirements = filesha1("${local.functions_dir}/requirements.txt")
  }

  provisioner "local-exec" {
    interpreter = ["PowerShell", "-NoProfile", "-Command"]
    command     = <<-EOT
      $ErrorActionPreference = "Stop"
      $layer = "${abspath(local.build_dir)}/layer"
      if (Test-Path $layer) { Remove-Item -Recurse -Force $layer }
      New-Item -ItemType Directory -Force -Path "$layer/python" | Out-Null
      python -m pip install --quiet --upgrade --target "$layer/python" --platform manylinux2014_x86_64 --implementation cp --python-version 3.12 --only-binary=:all: -r "${abspath(local.functions_dir)}/requirements.txt"
      if ($LASTEXITCODE -ne 0) { throw "pip install завершився з помилкою" }
    EOT
  }
}

data "archive_file" "layer" {
  type        = "zip"
  source_dir  = "${local.build_dir}/layer"
  output_path = "${local.build_dir}/layer.zip"
  depends_on  = [null_resource.layer]
}

data "archive_file" "functions" {
  type        = "zip"
  source_dir  = local.functions_dir
  output_path = "${local.build_dir}/functions.zip"
  excludes    = ["requirements.txt"]
}

resource "aws_lambda_layer_version" "deps" {
  layer_name               = "${var.project}-python-deps"
  filename                 = data.archive_file.layer.output_path
  source_code_hash         = data.archive_file.layer.output_base64sha256
  compatible_runtimes      = ["python3.12"]
  compatible_architectures = ["x86_64"]
}

# Логи створюємо самі: з терміном зберігання і щоб terraform destroy їх прибирав
resource "aws_cloudwatch_log_group" "receiver" {
  name              = "/aws/lambda/${var.project}-receiver"
  retention_in_days = 7
}

resource "aws_cloudwatch_log_group" "processor" {
  name              = "/aws/lambda/${var.project}-processor"
  retention_in_days = 7
}

resource "aws_cloudwatch_log_group" "history" {
  name              = "/aws/lambda/${var.project}-history"
  retention_in_days = 7
}

locals {
  db_env = {
    DB_HOST     = aws_db_instance.main.address
    DB_PORT     = "5432"
    DB_NAME     = aws_db_instance.main.db_name
    DB_USER     = aws_db_instance.main.username
    DB_PASSWORD = random_password.db.result
  }
}

resource "aws_lambda_function" "receiver" {
  function_name    = "${var.project}-receiver"
  role             = aws_iam_role.receiver.arn
  runtime          = "python3.12"
  architectures    = ["x86_64"]
  handler          = "receiver.handler"
  filename         = data.archive_file.functions.output_path
  source_code_hash = data.archive_file.functions.output_base64sha256
  timeout          = 10
  memory_size      = 256

  environment {
    variables = {
      QUEUE_URL      = aws_sqs_queue.main.url
      INGEST_API_KEY = random_password.api_key.result
    }
  }
  depends_on = [aws_cloudwatch_log_group.receiver, aws_iam_role_policy_attachment.receiver_logs]
}

resource "aws_lambda_function" "processor" {
  function_name    = "${var.project}-processor"
  role             = aws_iam_role.processor.arn
  runtime          = "python3.12"
  architectures    = ["x86_64"]
  handler          = "processor.handler"
  filename         = data.archive_file.functions.output_path
  source_code_hash = data.archive_file.functions.output_base64sha256
  layers           = [aws_lambda_layer_version.deps.arn]
  timeout          = 30
  memory_size      = 256

  vpc_config {
    subnet_ids         = aws_subnet.private[*].id
    security_group_ids = [aws_security_group.lambda.id]
  }
  environment {
    variables = local.db_env
  }
  depends_on = [aws_cloudwatch_log_group.processor, aws_iam_role_policy_attachment.processor_vpc]
}

resource "aws_lambda_function" "history" {
  function_name    = "${var.project}-history"
  role             = aws_iam_role.history.arn
  runtime          = "python3.12"
  architectures    = ["x86_64"]
  handler          = "history.handler"
  filename         = data.archive_file.functions.output_path
  source_code_hash = data.archive_file.functions.output_base64sha256
  layers           = [aws_lambda_layer_version.deps.arn]
  timeout          = 15
  memory_size      = 256

  vpc_config {
    subnet_ids         = aws_subnet.private[*].id
    security_group_ids = [aws_security_group.lambda.id]
  }
  environment {
    variables = merge(local.db_env, { INGEST_API_KEY = random_password.api_key.result })
  }
  depends_on = [aws_cloudwatch_log_group.history, aws_iam_role_policy_attachment.history_vpc]
}

# Тригер: надходження повідомлень у чергу -> батчі до 10 штук -> processor
resource "aws_lambda_event_source_mapping" "processor" {
  event_source_arn                   = aws_sqs_queue.main.arn
  function_name                      = aws_lambda_function.processor.arn
  batch_size                         = 10
  maximum_batching_window_in_seconds = 1
  function_response_types            = ["ReportBatchItemFailures"]

  scaling_config {
    maximum_concurrency = var.processor_max_concurrency
  }

  depends_on = [aws_iam_role_policy_attachment.processor_sqs]
}
