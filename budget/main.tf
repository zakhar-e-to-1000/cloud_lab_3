# Бюджет із email-сповіщеннями (вимога лабораторної 1; повторно використовується в лабораторній 3).
# Це окремий Terraform-корінь: його застосовують ПЕРШИМ і не знищують разом з лабораторними.
terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

variable "region" {
  type    = string
  default = "eu-central-1"
}

variable "budget_email" {
  type        = string
  description = "Email для сповіщень про витрати"
}

variable "monthly_limit_usd" {
  type    = number
  default = 10
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { Project = "cloud-labs", ManagedBy = "terraform" }
  }
}

resource "aws_budgets_budget" "monthly" {
  name         = "cloud-labs-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_limit_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 50
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_email]
  }
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_email]
  }
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.budget_email]
  }
}

output "budget_name" {
  value = aws_budgets_budget.monthly.name
}
