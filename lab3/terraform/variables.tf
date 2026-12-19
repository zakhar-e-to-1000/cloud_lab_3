variable "region" {
  type    = string
  default = "eu-central-1"
}

variable "project" {
  type    = string
  default = "lab3"
}

variable "db_instance_class" {
  type    = string
  default = "db.t4g.micro"
}

variable "processor_max_concurrency" {
  type        = number
  default     = 5
  description = "Максимум одночасних виконань функції-обробника (захист ліміту з'єднань до бази). Мінімум 2."
}
