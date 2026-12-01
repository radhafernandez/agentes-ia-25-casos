# Caso 25 en AWS: conexión con Snowflake, secreto de los flujos de Teams (solo el gateway lo lee) y tareas programadas
# (resumen semanal y uso mensual) con el usuario de servicio de Snowflake por federación de identidades (WIF): el rol
# del runtime se autentica sin secretos. Después del apply, cree el usuario de servicio con la salida runtime_role_arn:
#   python scripts/deploy_snowflake.py ... --wif aws --wif-valor $(terraform output -raw runtime_role_arn)
# Antes del apply completo: make package-scheduler-aws
# Valor del secreto (con la CLI, nunca en Terraform):
#   aws secretsmanager put-secret-value --secret-id <teams_webhooks_secret_arn> --secret-string file://<archivo>   (contenido: {"ventas-metro":"https://...", ...})

variable "snowflake_account" {
  description = "Identificador de la cuenta de Snowflake (<org>-<cuenta>)"
  type        = string
  validation {
    condition     = can(regex("^[A-Za-z0-9_-]+$", var.snowflake_account))
    error_message = "snowflake_account debe ser <org>-<cuenta>."
  }
}

variable "snowflake_warehouse" {
  type    = string
  default = "WH_ASISTENTE_VENTAS"
}

variable "entra_tenant_id" {
  type = string
}

variable "snowflake_app_id_uri" {
  description = "Application ID URI del recurso de Snowflake en Entra ID (api://...): audiencia de los tokens que reenvía el gateway"
  type        = string
}

variable "snowflake_scope" {
  description = "Alcance del recurso de Snowflake que deben traer los tokens"
  type        = string
  default     = "session:role-any"
}

variable "allowed_origins" {
  description = "Orígenes permitidos para el navegador (pestaña de Teams o web), separados por coma"
  type        = string
  default     = ""
}

variable "schedule_timezone" {
  type    = string
  default = "America/Santo_Domingo"
}

data "aws_caller_identity" "me" {}

locals {
  snowflake_account_url = "https://${lower(var.snowflake_account)}.snowflakecomputing.com"
  snow_env = {
    SNOWFLAKE_ACCOUNT      = var.snowflake_account
    SNOWFLAKE_WIF_PROVIDER = "AWS"
    SNOWFLAKE_USER         = "SVC_ASISTENTE_VENTAS"
    SNOWFLAKE_WAREHOUSE    = var.snowflake_warehouse
    SNOWFLAKE_ROLE         = "VENTAS_SERVICIO"
  }
}

resource "aws_secretsmanager_secret" "teams_webhooks" {
  # checkov:skip=CKV2_AWS_57:URLs de flujos de Workflows de Teams; se rotan regenerando el flujo (runbook)
  name                    = "snowflake-sales/${var.env}/teams-webhooks"
  description             = "URLs de los flujos de Teams por canal (JSON); solo el gateway las lee"
  kms_key_id              = module.base.kms_key_arn
  recovery_window_in_days = 7
}

# ---------- Tareas programadas ----------
module "weekly" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "snow"
  env                 = var.env
  job                 = "weekly"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "weekly" }
  schedule_expression = "cron(0 6 ? * MON *)"
  timezone            = var.schedule_timezone
}

module "usage" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "snow"
  env                 = var.env
  job                 = "usage"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "usage" }
  schedule_expression = "cron(0 7 1 * ? *)"
  timezone            = var.schedule_timezone
}

output "runtime_role_arn" {
  description = "Para el usuario de servicio de Snowflake (WIF): --wif aws --wif-valor <este valor>"
  value       = module.base.runtime_role_arn
}
output "teams_webhooks_secret_arn" { value = aws_secretsmanager_secret.teams_webhooks.arn }
