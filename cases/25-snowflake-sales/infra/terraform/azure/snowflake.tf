# Caso 25 en Azure: conexión con Snowflake, Key Vault propio del gateway para los flujos de Teams (la identidad del
# agente lee todos los secretos del Key Vault base; en este no tiene rol) y tareas programadas (Container Apps Jobs)
# con el usuario de servicio de Snowflake por federación de identidades. Después del apply:
#   python scripts/deploy_snowflake.py ... --wif azure --entra-tenant <inquilino> --wif-valor $(terraform output -raw agent_identity_principal_id) \
#     --wif-adicional foundry=$(terraform output -raw foundry_principal_id)
# Valor del secreto: az keyvault secret set --vault-name <gateway_vault_name> -n teams-webhooks --file <archivo>   (contenido: {"ventas-metro":"https://..."})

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
  description = "Application ID URI del recurso de Snowflake en Entra ID (api://...)"
  type        = string
}

variable "snowflake_scope" {
  type    = string
  default = "session:role-any"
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

variable "secret_officer_object_ids" {
  description = "Personas o grupos que cargan las URL de los flujos de Teams en el Key Vault del gateway"
  type        = list(string)
  default     = []
}

data "azurerm_client_config" "current" {}

locals {
  name                  = "snowflake-sales"
  snowflake_account_url = "https://${lower(var.snowflake_account)}.snowflakecomputing.com"
  snow_env = {
    SNOWFLAKE_ACCOUNT      = var.snowflake_account
    SNOWFLAKE_WIF_PROVIDER = "AZURE"
    SNOWFLAKE_USER         = "SVC_ASISTENTE_VENTAS"
    SNOWFLAKE_WAREHOUSE    = var.snowflake_warehouse
    SNOWFLAKE_ROLE         = "VENTAS_SERVICIO"
  }
  job_env = merge({
    AGENT_CLOUD                = "azure"
    AGENT_ENV                  = var.env
    AZURE_CLIENT_ID            = module.base.agent_identity_client_id
    MANAGED_IDENTITY_CLIENT_ID = module.base.agent_identity_client_id # el conector de Snowflake usa esta variable (WIF)
    FOUNDRY_PROJECT_ENDPOINT   = module.base.foundry_project_endpoint
    AGENT_MODEL_ID             = "principal"
    AGENT_FAST_MODEL_ID        = "rapido"
    AZURE_STORAGE_ACCOUNT_URL  = module.base.storage_account_url
    AGENT_CONTAINER            = module.base.storage_container
  }, local.snow_env)
  # Los cron de Container Apps van en UTC: lunes 06:00 y día 1 a las 07:00 de Santo Domingo
  jobs = {
    weekly = { action = "weekly", cron = "0 10 * * 1" }
    usage  = { action = "usage", cron = "0 11 1 * *" }
  }
}

# ---------- Key Vault del gateway (URL de los flujos de Teams) ----------
module "gateway_vault" {
  source                    = "../../../../../platform/infra/terraform/modules/azure-editorial-vault"
  name                      = "${local.name}-gw"
  env                       = var.env
  location                  = var.location
  resource_group_name       = module.base.resource_group_name
  secret_officer_object_ids = var.secret_officer_object_ids
}

resource "azurerm_role_assignment" "gateway_vault" {
  scope                = module.gateway_vault.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.gateway.principal_id
  principal_type       = "ServicePrincipal"
}

# ---------- Tareas programadas ----------
module "weekly" {
  source                       = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                         = "snow"
  env                          = var.env
  job                          = "weekly"
  location                     = var.location
  resource_group_name          = module.base.resource_group_name
  log_analytics_workspace_id   = module.base.log_analytics_workspace_id
  acr_id                       = azurerm_container_registry.acr.id
  acr_login_server             = azurerm_container_registry.acr.login_server
  image                        = "${azurerm_container_registry.acr.login_server}/snowflake-sales:${var.image_tag}"
  identity_id                  = module.base.agent_identity_id
  identity_principal_id        = module.base.agent_identity_principal_id
  command                      = ["python", "-m", "agentkit.jobs", "snow_agent", local.jobs.weekly.action, "{}"]
  cron                         = local.jobs.weekly.cron
  timeout_seconds              = 1800
  container_app_environment_id = ""
  create_acr_pull              = true
  environment                  = local.job_env
}

module "usage" {
  source                       = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                         = "snow"
  env                          = var.env
  job                          = "usage"
  location                     = var.location
  resource_group_name          = module.base.resource_group_name
  log_analytics_workspace_id   = module.base.log_analytics_workspace_id
  acr_id                       = azurerm_container_registry.acr.id
  acr_login_server             = azurerm_container_registry.acr.login_server
  image                        = "${azurerm_container_registry.acr.login_server}/snowflake-sales:${var.image_tag}"
  identity_id                  = module.base.agent_identity_id
  identity_principal_id        = module.base.agent_identity_principal_id
  command                      = ["python", "-m", "agentkit.jobs", "snow_agent", local.jobs.usage.action, "{}"]
  cron                         = local.jobs.usage.cron
  container_app_environment_id = module.weekly.environment_id
  create_acr_pull              = false
  environment                  = local.job_env
}

output "agent_identity_principal_id" {
  description = "Para el usuario de servicio de Snowflake (WIF): --wif azure --wif-valor <este valor> (tareas programadas)"
  value       = module.base.agent_identity_principal_id
}
output "foundry_principal_id" {
  description = "Identidad del proyecto de Foundry (hosted agent): --wif-adicional foundry=<este valor>"
  value       = data.azurerm_cognitive_account.foundry.identity[0].principal_id
}
output "gateway_vault_name" { value = module.gateway_vault.name }
output "hosted_agent_extra_env" {
  description = "Variables para register_hosted_agent.py (--extra-env por cada una)"
  value       = local.snow_env
}
