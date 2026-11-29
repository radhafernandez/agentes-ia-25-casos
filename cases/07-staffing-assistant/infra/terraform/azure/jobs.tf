# Planificación semanal automática con Container Apps Job (jueves 18:00 UTC = 2:00 p. m. en Santo Domingo).

module "weekly_plan" {
  source                     = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                       = "staffing"
  env                        = var.env
  job                        = "plan"
  location                   = var.location
  resource_group_name        = module.base.resource_group_name
  log_analytics_workspace_id = module.base.log_analytics_workspace_id
  acr_id                     = azurerm_container_registry.acr.id
  acr_login_server           = azurerm_container_registry.acr.login_server
  image                      = "${azurerm_container_registry.acr.login_server}/staffing-assistant:${var.image_tag}"
  identity_id                = module.base.agent_identity_id
  identity_principal_id      = module.base.agent_identity_principal_id
  command                    = ["python", "-m", "agentkit.jobs", "staffing_agent", "plan_week", "{\"week_start\": \"next\"}"]
  cron                       = "0 18 * * 4"
  environment = {
    AGENT_CLOUD               = "azure"
    AZURE_CLIENT_ID           = module.base.agent_identity_client_id
    FOUNDRY_PROJECT_ENDPOINT  = module.base.foundry_project_endpoint
    AGENT_MODEL_ID            = "principal"
    AGENT_FAST_MODEL_ID       = "rapido"
    AZURE_STORAGE_ACCOUNT_URL = module.base.storage_account_url
    AGENT_CONTAINER           = module.base.storage_container
  }
}

variable "image_tag" {
  type    = string
  default = "local"
}
