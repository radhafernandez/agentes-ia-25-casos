# Caso 24 en AWS: datos de Salesforce, llave KMS de la bóveda de tokens (solo el gateway la usa), secretos sin valor en
# el estado, tareas programadas (higiene semanal y reporte mensual) con el usuario de integración de solo lectura.
# Antes del apply completo: make package-scheduler-aws
# Valores de los secretos (con la CLI, nunca en Terraform):
#   aws secretsmanager put-secret-value --secret-id <sf_integration_secret_arn> --secret-string file://<archivo>   (contenido: {"client_id":"...","client_secret":"..."})
#   aws secretsmanager put-secret-value --secret-id <sf_client_secret_arn> --secret-string file://<archivo>   (opcional)   (contenido: <secreto de la app de usuarios>)

variable "sf_login_url" {
  description = "Mi dominio de Salesforce (https://<dominio>.my.salesforce.com o el sandbox)"
  type        = string
  validation {
    condition     = startswith(var.sf_login_url, "https://")
    error_message = "sf_login_url debe ser https."
  }
}

variable "sf_client_id" {
  description = "Consumer key de la External Client App de usuarios (OAuth con PKCE)"
  type        = string
}

variable "sf_redirect_uri" {
  description = "URL de retorno registrada en la External Client App: <gateway_url>/api/salesforce/callback (se completa tras el primer apply)"
  type        = string
  default     = ""
}

variable "sf_app_requires_secret" {
  description = "La app de usuarios exige secreto además de PKCE (recomendado: no)"
  type        = bool
  default     = false
}

variable "entra_tenant_id" {
  type = string
}

variable "entra_audience" {
  description = "Audiencias aceptadas del token de Entra ID (api://<host>/<client-id>,<client-id>)"
  type        = string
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
  sales_env = {
    SF_LOGIN_URL             = var.sf_login_url
    SF_INTEGRATION_SECRET_ID = aws_secretsmanager_secret.sf_integration.arn
  }
}

# ---------- Bóveda de refresh tokens: llave propia; solo el rol del gateway cifra y descifra, con contexto oid ----------
locals {
  kms_admin_actions = [
    "kms:Create*", "kms:Describe*", "kms:Enable*", "kms:List*", "kms:Put*", "kms:Update*", "kms:Revoke*", "kms:Disable*", "kms:Get*",
    "kms:Delete*", "kms:TagResource", "kms:UntagResource", "kms:ScheduleKeyDeletion", "kms:CancelKeyDeletion", "kms:RotateKeyOnDemand",
  ]
}

data "aws_iam_policy_document" "token_key" {
  # checkov:skip=CKV_AWS_111:Política de llave KMS: Resource "*" es la propia llave; la administración queda en la cuenta
  # checkov:skip=CKV_AWS_356:Política de llave KMS: Resource "*" es la propia llave
  # checkov:skip=CKV_AWS_109:Política de llave KMS: la cuenta administra la llave (requisito de AWS para no perder el control), sin usarla
  # La cuenta administra la llave pero no la usa: Encrypt, Decrypt, ReEncrypt y GenerateDataKey quedan solo para el
  # gateway. Para descifrar, alguien tendría que cambiar esta política (queda en CloudTrail).
  statement {
    sid       = "AdminWithoutUse"
    actions   = local.kms_admin_actions
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${data.aws_caller_identity.me.account_id}:root"]
    }
  }
  statement {
    sid       = "GatewayOnly"
    actions   = ["kms:Encrypt", "kms:Decrypt"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = [aws_iam_role.gateway.arn]
    }
    condition {
      test     = "ForAllValues:StringEquals"
      variable = "kms:EncryptionContextKeys"
      values   = ["oid"]
    }
  }
}

resource "aws_kms_key" "tokens" {
  description             = "Refresh tokens de Salesforce del caso 24 (solo el gateway)"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  policy                  = data.aws_iam_policy_document.token_key.json
}

resource "aws_kms_alias" "tokens" {
  name          = "alias/salesforce-assistant-${var.env}-tokens"
  target_key_id = aws_kms_key.tokens.key_id
}

# ---------- Secretos ----------
resource "aws_secretsmanager_secret" "sf_integration" {
  # checkov:skip=CKV2_AWS_57:Secreto emitido por Salesforce (External Client App); se rota en Salesforce (runbook)
  name                    = "salesforce-assistant/${var.env}/integration"
  description             = "Client credentials del usuario de integración de solo lectura (higiene programada)"
  kms_key_id              = module.base.kms_key_arn
  recovery_window_in_days = 7
}

resource "aws_secretsmanager_secret" "sf_client" {
  # checkov:skip=CKV2_AWS_57:Secreto emitido por Salesforce (External Client App); se rota en Salesforce (runbook)
  count                   = var.sf_app_requires_secret ? 1 : 0
  name                    = "salesforce-assistant/${var.env}/user-app"
  description             = "Secreto de la app de usuarios (solo si la app lo exige además de PKCE)"
  kms_key_id              = module.base.kms_key_arn
  recovery_window_in_days = 7
}

data "aws_iam_policy_document" "runtime_integration" {
  statement {
    sid       = "IntegrationSecret"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [aws_secretsmanager_secret.sf_integration.arn]
  }
}

resource "aws_iam_role_policy" "runtime_integration" {
  name   = "salesforce-integration"
  role   = module.base.runtime_role_name
  policy = data.aws_iam_policy_document.runtime_integration.json
}

# ---------- Tareas programadas ----------
module "hygiene" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "sales"
  env                 = var.env
  job                 = "hygiene"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "hygiene" }
  schedule_expression = "cron(0 6 ? * MON *)"
  timezone            = var.schedule_timezone
}

module "report" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "sales"
  env                 = var.env
  job                 = "report"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "report" }
  schedule_expression = "cron(0 7 1 * ? *)"
  timezone            = var.schedule_timezone
}

output "token_kms_key_arn" { value = aws_kms_key.tokens.arn }
output "sf_integration_secret_arn" { value = aws_secretsmanager_secret.sf_integration.arn }
output "sf_client_secret_arn" { value = one(aws_secretsmanager_secret.sf_client[*].arn) }
