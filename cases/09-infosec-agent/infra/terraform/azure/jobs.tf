# Triage cada hora y vulnerabilidades diarias con Container Apps Jobs (comparten entorno).

locals {
  job_env = {
    AGENT_CLOUD                = "azure"
    AZURE_CLIENT_ID            = module.base.agent_identity_client_id
    FOUNDRY_PROJECT_ENDPOINT   = module.base.foundry_project_endpoint
    AGENT_MODEL_ID             = "principal"
    AGENT_FAST_MODEL_ID        = "rapido"
    AZURE_STORAGE_ACCOUNT_URL  = module.base.storage_account_url
    AGENT_CONTAINER            = module.base.storage_container
    LOG_ANALYTICS_WORKSPACE_ID = data.azurerm_log_analytics_workspace.this.workspace_id
  }
  image = "${azurerm_container_registry.acr.login_server}/infosec-agent:${var.image_tag}"
}

module "triage" {
  source                     = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                       = "infosec"
  env                        = var.env
  job                        = "triage"
  location                   = var.location
  resource_group_name        = module.base.resource_group_name
  log_analytics_workspace_id = module.base.log_analytics_workspace_id
  acr_id                     = azurerm_container_registry.acr.id
  acr_login_server           = azurerm_container_registry.acr.login_server
  image                      = local.image
  identity_id                = module.base.agent_identity_id
  identity_principal_id      = module.base.agent_identity_principal_id
  command                    = ["python", "-m", "agentkit.jobs", "infosec_agent", "triage", "{\"hours\": 48}"]
  cron                       = "0 * * * *"
  environment                = local.job_env
}

module "vulns" {
  source                       = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                         = "infosec"
  env                          = var.env
  job                          = "vulns"
  location                     = var.location
  resource_group_name          = module.base.resource_group_name
  log_analytics_workspace_id   = module.base.log_analytics_workspace_id
  acr_id                       = azurerm_container_registry.acr.id
  acr_login_server             = azurerm_container_registry.acr.login_server
  image                        = local.image
  identity_id                  = module.base.agent_identity_id
  identity_principal_id        = module.base.agent_identity_principal_id
  command                      = ["python", "-m", "agentkit.jobs", "infosec_agent", "vulns", "{\"refresh\": true}"]
  cron                         = "0 10 * * *"
  environment                  = local.job_env
  container_app_environment_id = module.triage.environment_id
  create_acr_pull              = false
}

variable "image_tag" {
  type    = string
  default = "local"
}
