variable "name" { type = string }
variable "env" { type = string }
variable "job" { type = string }
variable "region" { type = string }
variable "reasoning_engine_id" { type = string }
variable "service_account" {
  description = "Cuenta de servicio con roles/aiplatform.user sobre el Reasoning Engine"
  type        = string
}
variable "message" {
  description = "Instrucción para el agente (ej. 'Ejecuta batch_extract')"
  type        = string
}
variable "schedule" {
  description = "Cron de Cloud Scheduler"
  type        = string
}
variable "time_zone" {
  type    = string
  default = "America/New_York"
}
variable "enabled" {
  type    = bool
  default = true
}
