# Черга недоставлених повідомлень: після 3 невдалих спроб повідомлення не губиться
# і не крутиться вічно, а переходить сюди для ручного розбору.
resource "aws_sqs_queue" "dlq" {
  name                      = "${var.project}-telemetry-dlq"
  message_retention_seconds = 1209600 # 14 днів
}

resource "aws_sqs_queue" "main" {
  name = "${var.project}-telemetry"
  # >= 6 x таймаут функції-обробника (30 с), як радить AWS для тригера Lambda
  visibility_timeout_seconds = 180
  message_retention_seconds  = 345600 # 4 дні
  receive_wait_time_seconds  = 20     # long polling

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = 3
  })
}
