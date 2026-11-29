variable "name" { type = string }
variable "env" { type = string }
variable "job" {
  description = "Nombre corto del trabajo (ej. batch)"
  type        = string
}
variable "agent_runtime_arn" { type = string }
variable "kms_key_arn" { type = string }
variable "package_dir" {
  description = "Carpeta con aws_lambda_invoke.py y boto3 (make package-scheduler-aws)"
  type        = string
}
variable "payload" {
  description = "Payload que recibe el runtime, ej. { action = \"batch_extract\" }"
  type        = any
}
variable "schedule_expression" {
  description = "cron(...) o rate(...) de EventBridge Scheduler"
  type        = string
}
variable "timezone" {
  type    = string
  default = "America/New_York"
}
variable "timeout_seconds" {
  type    = number
  default = 900
}
variable "enabled" {
  type    = bool
  default = true
}
