# Reporte diario con Container Apps Job, en el mismo entorno que el gateway.

module "daily_report" {
  source                       = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                         = "support"
  env                          = var.env
  job                          = "report"
  location                     = var.location
  resource_group_name          = module.base.resource_group_name
  log_analytics_workspace_id   = module.base.log_analytics_workspace_id
  acr_id                       = azurerm_container_registry.acr.id
  acr_login_server             = azurerm_container_registry.acr.login_server
  image                        = "${azurerm_container_registry.acr.login_server}/support-chatbot-gateway:${var.gateway_image_tag}"
  identity_id                  = module.base.agent_identity_id
  identity_principal_id        = module.base.agent_identity_principal_id
  command                      = ["python", "-m", "agentkit.jobs", "support_agent", "report", "{\"yesterday\": true}"]
  cron                         = "0 6 * * *"
  container_app_environment_id = azurerm_container_app_environment.gateway.id
  create_acr_pull              = false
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
