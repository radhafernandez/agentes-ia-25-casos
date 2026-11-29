# Revisión diaria de fuentes y digest semanal (EventBridge Scheduler -> Lambda -> AgentCore Runtime).
# Antes de aplicar: make package-scheduler-aws

module "scan" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "compet"
  env                 = var.env
  job                 = "scan"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "scan" }
  schedule_expression = var.scan_schedule
  timezone            = var.timezone
}

module "digest" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "compet"
  env                 = var.env
  job                 = "digest"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "digest", days = 7 }
  schedule_expression = var.digest_schedule
  timezone            = var.timezone
}

variable "scan_schedule" {
  type    = string
  default = "cron(0 6 * * ? *)"
}

variable "digest_schedule" {
  type    = string
  default = "cron(30 7 ? * MON *)"
}

variable "timezone" {
  type    = string
  default = "America/Santo_Domingo"
}

variable "crawler_user_agent" {
  description = "Nombre del bot y correo de contacto para las páginas vigiladas, ej. 'MiBancoCI/1.0 (ci@mibanco.com)'"
  type        = string
}

variable "sec_user_agent" {
  description = "Empresa y correo de contacto exigidos por la SEC (benchmark XBRL)"
  type        = string
}

variable "web_source" {
  description = "http (sitios reales) o store (páginas de ejemplo en web/fixtures)"
  type        = string
  default     = "http"
}

variable "edgar_source" {
  type    = string
  default = "sec"
}
