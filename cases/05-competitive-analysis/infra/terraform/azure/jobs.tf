# Revisión diaria y digest semanal con Container Apps Jobs (comparten entorno).

locals {
  job_env = {
    AGENT_CLOUD               = "azure"
    AZURE_CLIENT_ID           = module.base.agent_identity_client_id
    FOUNDRY_PROJECT_ENDPOINT  = module.base.foundry_project_endpoint
    AGENT_MODEL_ID            = "principal"
    AGENT_FAST_MODEL_ID       = "rapido"
    AZURE_STORAGE_ACCOUNT_URL = module.base.storage_account_url
    AGENT_CONTAINER           = module.base.storage_container
    CRAWLER_USER_AGENT        = var.crawler_user_agent
    SEC_USER_AGENT            = var.sec_user_agent
    WEB_SOURCE                = var.web_source
    EDGAR_SOURCE              = var.edgar_source
  }
  image = "${azurerm_container_registry.acr.login_server}/competitive-analysis:${var.image_tag}"
}

module "scan" {
  source                     = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                       = "compet"
  env                        = var.env
  job                        = "scan"
  location                   = var.location
  resource_group_name        = module.base.resource_group_name
  log_analytics_workspace_id = module.base.log_analytics_workspace_id
  acr_id                     = azurerm_container_registry.acr.id
  acr_login_server           = azurerm_container_registry.acr.login_server
  image                      = local.image
  identity_id                = module.base.agent_identity_id
  identity_principal_id      = module.base.agent_identity_principal_id
  command                    = ["python", "-m", "agentkit.jobs", "competitive_agent", "scan"]
  cron                       = "0 10 * * *"
  environment                = local.job_env
}

module "digest" {
  source                       = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                         = "compet"
  env                          = var.env
  job                          = "digest"
  location                     = var.location
  resource_group_name          = module.base.resource_group_name
  log_analytics_workspace_id   = module.base.log_analytics_workspace_id
  acr_id                       = azurerm_container_registry.acr.id
  acr_login_server             = azurerm_container_registry.acr.login_server
  image                        = local.image
  identity_id                  = module.base.agent_identity_id
  identity_principal_id        = module.base.agent_identity_principal_id
  command                      = ["python", "-m", "agentkit.jobs", "competitive_agent", "digest", "{\"days\": 7}"]
  cron                         = "30 11 * * 1"
  environment                  = local.job_env
  container_app_environment_id = module.scan.environment_id
  create_acr_pull              = false
}

variable "image_tag" {
  type    = string
  default = "local"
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
