output "ingest_url" {
  description = "Публічна адреса приймача (ENDPOINT_URL для емулятора)"
  value       = "${aws_apigatewayv2_api.http.api_endpoint}/ingest"
}

output "api_base_url" {
  value = aws_apigatewayv2_api.http.api_endpoint
}

output "api_key" {
  description = "Ключ доступу (API_KEY). Показати: terraform output -raw api_key"
  value       = random_password.api_key.result
  sensitive   = true
}

output "queue_url" {
  value = aws_sqs_queue.main.url
}

output "dlq_url" {
  value = aws_sqs_queue.dlq.url
}

output "db_endpoint" {
  value = aws_db_instance.main.address
}
