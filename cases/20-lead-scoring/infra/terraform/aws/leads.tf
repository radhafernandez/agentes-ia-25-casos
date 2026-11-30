# Caso 20 en AWS: secretos de integración (sin valores en el estado de Terraform), variables del agente y tareas.
# Cargue los valores con la CLI (README, fase 1): aws secretsmanager put-secret-value --secret-id <arn> --secret-string ...
# Tareas: leads nuevos del CRM cada 15 minutos, reentrenamiento el día 1 de cada mes (candidato, no se publica solo)
# y monitoreo diario. Antes: make package-scheduler-aws

variable "crm_provider" {
  description = "CRM de origen: local (ejemplo), hubspot, salesforce o dynamics"
  type        = string
  default     = "local"
  validation {
    condition     = contains(["local", "hubspot", "salesforce", "dynamics"], var.crm_provider)
    error_message = "crm_provider: local, hubspot, salesforce o dynamics."
  }
}

variable "dynamics_url" {
  description = "URL del entorno de Dataverse (https://<org>.crm.dynamics.com) si crm_provider = dynamics"
  type        = string
  default     = ""
}

variable "enrichment_provider" {
  description = "Fuente firmográfica: local (archivo de ejemplo) o http (proveedor licenciado)"
  type        = string
  default     = "local"
  validation {
    condition     = contains(["local", "http"], var.enrichment_provider)
    error_message = "enrichment_provider: local o http."
  }
}

variable "enrichment_url" {
  description = "Endpoint del proveedor firmográfico (recibe ?domain=)"
  type        = string
  default     = ""
}

variable "alert_webhook_url" {
  description = "Webhook de Teams, Slack o Google Chat para alertas (deriva, calibración, equipos sin capacidad)"
  type        = string
  default     = ""
}

locals {
  crm_secret_name = { hubspot = "HUBSPOT_TOKEN", salesforce = "SALESFORCE_CREDENTIALS", dynamics = "DYNAMICS_CREDENTIALS" }
  secret_arns     = concat(aws_secretsmanager_secret.crm[*].arn, aws_secretsmanager_secret.enrichment[*].arn)
  lead_env = merge(
    {
      CRM_PROVIDER        = var.crm_provider
      DYNAMICS_URL        = var.dynamics_url
      ENRICHMENT_PROVIDER = var.enrichment_provider
      ENRICHMENT_URL      = var.enrichment_url
      ALERT_WEBHOOK_URL   = var.alert_webhook_url
    },
    var.crm_provider == "local" ? {} : { "${local.crm_secret_name[var.crm_provider]}_SECRET_ID" = aws_secretsmanager_secret.crm[0].arn },
    var.enrichment_provider == "http" ? { ENRICHMENT_API_KEY_SECRET_ID = aws_secretsmanager_secret.enrichment[0].arn } : {},
  )
}

resource "aws_secretsmanager_secret" "crm" {
  # checkov:skip=CKV2_AWS_57:Credencial emitida por el CRM; se rota en el CRM y se actualiza con put-secret-value (runbook)
  count                   = var.crm_provider == "local" ? 0 : 1
  name                    = "lead-scoring/${var.env}/crm"
  description             = "Credencial del CRM (${var.crm_provider})"
  kms_key_id              = module.base.kms_key_arn
  recovery_window_in_days = 7
}

resource "aws_secretsmanager_secret" "enrichment" {
  # checkov:skip=CKV2_AWS_57:Llave emitida por el proveedor de datos; se rota en su portal (runbook)
  count                   = var.enrichment_provider == "http" ? 1 : 0
  name                    = "lead-scoring/${var.env}/enrichment"
  description             = "Llave del proveedor firmográfico"
  kms_key_id              = module.base.kms_key_arn
  recovery_window_in_days = 7
}

data "aws_iam_policy_document" "secrets" {
  count = length(local.secret_arns) > 0 ? 1 : 0
  statement {
    sid       = "ReadIntegrationSecrets"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = local.secret_arns
  }
}

resource "aws_iam_role_policy" "secrets" {
  count  = length(local.secret_arns) > 0 ? 1 : 0
  name   = "integration-secrets"
  role   = module.base.runtime_role_name
  policy = data.aws_iam_policy_document.secrets[0].json
}

module "score_pending" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "leads"
  env                 = var.env
  job                 = "score"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "score_pending" }
  schedule_expression = "rate(15 minutes)"
}

module "train" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "leads"
  env                 = var.env
  job                 = "train"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "train" }
  schedule_expression = "cron(0 3 1 * ? *)"
  timezone            = "UTC"
}

module "monitor" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "leads"
  env                 = var.env
  job                 = "monitor"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "monitor" }
  schedule_expression = "cron(0 11 * * ? *)"
  timezone            = "UTC"
}

output "crm_secret_arn" { value = one(aws_secretsmanager_secret.crm[*].arn) }
output "enrichment_secret_arn" { value = one(aws_secretsmanager_secret.enrichment[*].arn) }

# Dueño del modelo: publica candidatos con scripts/promote_model.py usando su propia identidad (el agente no puede).
# Referencie esta política en el conjunto de permisos del grupo dueño del modelo (identity/aws-identity-center).
data "aws_iam_policy_document" "model_owner" {
  statement {
    sid       = "ReadModels"
    actions   = ["s3:GetObject"]
    resources = ["${module.base.bucket_arn}/leads/models/*", "${module.base.bucket_arn}/leads/reports/*"]
  }
  statement {
    sid       = "ListModels"
    actions   = ["s3:ListBucket"]
    resources = [module.base.bucket_arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["leads/models/*", "leads/reports/*"]
    }
  }
  statement {
    sid       = "PublishModel"
    actions   = ["s3:PutObject"]
    resources = ["${module.base.bucket_arn}/leads/models/current.json", "${module.base.bucket_arn}/leads/models/history/*", "${module.base.bucket_arn}/leads/audit/*"]
  }
  statement {
    sid       = "Kms"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [module.base.kms_key_arn]
  }
}

resource "aws_iam_policy" "model_owner" {
  name        = "lead-scoring-${var.env}-model-owner"
  description = "Publicar modelos del caso 20 (dueño del modelo)"
  policy      = data.aws_iam_policy_document.model_owner.json
}

output "model_owner_policy_name" { value = aws_iam_policy.model_owner.name }
