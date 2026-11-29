# Revisión semanal de rendimiento (lunes 05:00 UTC) con Container Apps Job y la identidad del agente.

module "performance_review" {
  source                     = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                       = "database"
  env                        = var.env
  job                        = "perf"
  location                   = var.location
  resource_group_name        = module.base.resource_group_name
  log_analytics_workspace_id = module.base.log_analytics_workspace_id
  acr_id                     = azurerm_container_registry.acr.id
  acr_login_server           = azurerm_container_registry.acr.login_server
  image                      = "${azurerm_container_registry.acr.login_server}/database-assistant:${var.image_tag}"
  identity_id                = module.base.agent_identity_id
  identity_principal_id      = module.base.agent_identity_principal_id
  command                    = ["python", "-m", "agentkit.jobs", "db_agent", "performance_review", "{\"top\": 20}"]
  cron                       = "0 5 * * 1"
  environment = {
    AGENT_CLOUD               = "azure"
    AZURE_CLIENT_ID           = module.base.agent_identity_client_id
    FOUNDRY_PROJECT_ENDPOINT  = module.base.foundry_project_endpoint
    AGENT_MODEL_ID            = "principal"
    AGENT_FAST_MODEL_ID       = "rapido"
    AZURE_STORAGE_ACCOUNT_URL = module.base.storage_account_url
    AGENT_CONTAINER           = module.base.storage_container
    AGENT_DB                  = "azure"
    DB_HOST                   = local.db_host
    DB_NAME                   = var.db_name
    DB_USER                   = local.db_user
  }
}
