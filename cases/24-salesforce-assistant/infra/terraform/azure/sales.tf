# Caso 24 en Azure: datos de Salesforce, llave RSA de Key Vault para envolver la bóveda de tokens (solo la identidad
# del gateway), secretos cargados con la CLI y tareas programadas (Container Apps Jobs) con el usuario de integración.
# Valores: az keyvault secret set --vault-name <kv> -n sf-integration --file <archivo>   (contenido: {"client_id":"...","client_secret":"..."})
#          az keyvault secret set --vault-name <kv> -n sf-user-app --file <archivo>   (opcional)   (contenido: <secreto>)

variable "sf_login_url" {
  type = string
  validation {
    condition     = startswith(var.sf_login_url, "https://")
    error_message = "sf_login_url debe ser https."
  }
}

variable "sf_client_id" {
  type = string
}

variable "sf_redirect_uri" {
  description = "<gateway_url>/api/salesforce/callback (se completa tras el primer apply)"
  type        = string
  default     = ""
}

variable "sf_app_requires_secret" {
  type    = bool
  default = false
}

variable "entra_tenant_id" {
  type = string
}

variable "entra_audience" {
  type = string
}

variable "allowed_origins" {
  type    = string
  default = ""
}

variable "image_tag" {
  description = "Tag de la imagen del agente en el ACR (la usan las tareas)"
  type        = string
  default     = "v1"
}

data "azurerm_client_config" "current" {}

locals {
  name      = "salesforce-assistant"
  sales_env = { SF_LOGIN_URL = var.sf_login_url, SF_INTEGRATION_SECRET_ID = "sf-integration", KEY_VAULT_URI = module.base.key_vault_uri }
  job_env = merge({
    AGENT_CLOUD               = "azure"
    AGENT_ENV                 = var.env
    AZURE_CLIENT_ID           = module.base.agent_identity_client_id
    FOUNDRY_PROJECT_ENDPOINT  = module.base.foundry_project_endpoint
    AGENT_MODEL_ID            = "principal"
    AGENT_FAST_MODEL_ID       = "rapido"
    AZURE_STORAGE_ACCOUNT_URL = module.base.storage_account_url
    AGENT_CONTAINER           = module.base.storage_container
  }, local.sales_env)
  # Los cron de Container Apps van en UTC: lunes 06:00 y día 1 a las 07:00 de Santo Domingo
  jobs = {
    hygiene = { action = "hygiene", cron = "0 10 * * 1" }
    report  = { action = "report", cron = "0 11 1 * *" }
  }
}

# ---------- Llave de la bóveda de tokens ----------
# Quien despliega necesita crear la llave; la identidad del agente no tiene ningún rol sobre llaves.
resource "azurerm_role_assignment" "deployer_crypto" {
  scope                = module.base.key_vault_id
  role_definition_name = "Key Vault Crypto Officer"
  principal_id         = data.azurerm_client_config.current.object_id
}

resource "azurerm_key_vault_key" "tokens" {
  # checkov:skip=CKV_AZURE_112:Llave de software (Key Vault estándar); use Premium con HSM si la política lo exige
  name            = "sf-refresh-tokens"
  key_vault_id    = module.base.key_vault_id
  key_type        = "RSA"
  key_size        = 3072
  key_opts        = ["wrapKey", "unwrapKey"]
  expiration_date = timeadd(plantimestamp(), "17520h") # dos años; la rotación crea versiones nuevas
  rotation_policy {
    automatic {
      time_before_expiry = "P30D"
    }
    expire_after         = "P2Y"
    notify_before_expiry = "P30D"
  }
  lifecycle {
    ignore_changes = [expiration_date]
  }
  depends_on = [azurerm_role_assignment.deployer_crypto]
}

resource "azurerm_role_assignment" "gateway_tokens" {
  scope                = azurerm_key_vault_key.tokens.resource_versionless_id
  role_definition_name = "Key Vault Crypto User"
  principal_id         = azurerm_user_assigned_identity.gateway.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "gateway_user_app_secret" {
  count                = var.sf_app_requires_secret ? 1 : 0
  scope                = "${module.base.key_vault_id}/secrets/sf-user-app"
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.gateway.principal_id
  principal_type       = "ServicePrincipal"
}

# ---------- Tareas programadas ----------
module "hygiene" {
  source                       = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                         = "sales"
  env                          = var.env
  job                          = "hygiene"
  location                     = var.location
  resource_group_name          = module.base.resource_group_name
  log_analytics_workspace_id   = module.base.log_analytics_workspace_id
  acr_id                       = azurerm_container_registry.acr.id
  acr_login_server             = azurerm_container_registry.acr.login_server
  image                        = "${azurerm_container_registry.acr.login_server}/salesforce-assistant:${var.image_tag}"
  identity_id                  = module.base.agent_identity_id
  identity_principal_id        = module.base.agent_identity_principal_id
  command                      = ["python", "-m", "agentkit.jobs", "sf_agent", local.jobs.hygiene.action, "{}"]
  cron                         = local.jobs.hygiene.cron
  timeout_seconds              = 1800
  container_app_environment_id = ""
  create_acr_pull              = true
  environment                  = local.job_env
}

module "report" {
  source                       = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                         = "sales"
  env                          = var.env
  job                          = "report"
  location                     = var.location
  resource_group_name          = module.base.resource_group_name
  log_analytics_workspace_id   = module.base.log_analytics_workspace_id
  acr_id                       = azurerm_container_registry.acr.id
  acr_login_server             = azurerm_container_registry.acr.login_server
  image                        = "${azurerm_container_registry.acr.login_server}/salesforce-assistant:${var.image_tag}"
  identity_id                  = module.base.agent_identity_id
  identity_principal_id        = module.base.agent_identity_principal_id
  command                      = ["python", "-m", "agentkit.jobs", "sf_agent", local.jobs.report.action, "{}"]
  cron                         = local.jobs.report.cron
  container_app_environment_id = module.hygiene.environment_id
  create_acr_pull              = false
  environment                  = local.job_env
}

output "token_key_id" { value = azurerm_key_vault_key.tokens.id }
output "key_vault_uri" { value = module.base.key_vault_uri }
output "hosted_agent_extra_env" {
  description = "Variables para register_hosted_agent.py (--extra-env por cada una)"
  value       = local.sales_env
}
