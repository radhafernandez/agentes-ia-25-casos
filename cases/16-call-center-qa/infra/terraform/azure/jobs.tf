# Proceso nocturno (02:00 UTC): transcripción, normalización y evaluación.
module "nightly" {
  source                       = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                         = "callqa"
  env                          = var.env
  job                          = "nightly"
  location                     = var.location
  resource_group_name          = module.base.resource_group_name
  log_analytics_workspace_id   = module.base.log_analytics_workspace_id
  acr_id                       = azurerm_container_registry.acr.id
  acr_login_server             = azurerm_container_registry.acr.login_server
  image                        = "${azurerm_container_registry.acr.login_server}/call-center-qa:${var.image_tag}"
  identity_id                  = module.base.agent_identity_id
  identity_principal_id        = module.base.agent_identity_principal_id
  command                      = ["python", "-m", "agentkit.jobs", "qa_agent", "nightly", "{}"]
  cron                         = "0 2 * * *"
  container_app_environment_id = ""
  create_acr_pull              = true
  environment = {
    AGENT_CLOUD               = "azure"
    AZURE_CLIENT_ID           = module.base.agent_identity_client_id
    FOUNDRY_PROJECT_ENDPOINT  = module.base.foundry_project_endpoint
    AGENT_MODEL_ID            = "principal"
    AGENT_FAST_MODEL_ID       = "rapido"
    AZURE_STORAGE_ACCOUNT_URL = module.base.storage_account_url
    AGENT_CONTAINER           = module.base.storage_container
    QA_TRANSCRIBE             = "azure"
    QA_LANGUAGE               = var.qa_language
    SPEECH_ENDPOINT           = azurerm_cognitive_account.speech.endpoint
    QA_AUDIO_URI_PREFIX       = "${trimsuffix(module.base.storage_account_url, "/")}/${module.base.storage_container}"
    QA_RAW_URI_PREFIX         = "${trimsuffix(module.base.storage_account_url, "/")}/${module.base.storage_container}"
  }
}

# Reporte semanal (lunes 11:00 UTC) con el mismo entorno de Container Apps.
module "weekly" {
  source                       = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                         = "callqa"
  env                          = var.env
  job                          = "weekly"
  location                     = var.location
  resource_group_name          = module.base.resource_group_name
  log_analytics_workspace_id   = module.base.log_analytics_workspace_id
  acr_id                       = azurerm_container_registry.acr.id
  acr_login_server             = azurerm_container_registry.acr.login_server
  image                        = "${azurerm_container_registry.acr.login_server}/call-center-qa:${var.image_tag}"
  identity_id                  = module.base.agent_identity_id
  identity_principal_id        = module.base.agent_identity_principal_id
  command                      = ["python", "-m", "agentkit.jobs", "qa_agent", "weekly_report", "{}"]
  cron                         = "0 11 * * 1"
  container_app_environment_id = module.nightly.environment_id
  create_acr_pull              = false
  environment = {
    AGENT_CLOUD               = "azure"
    AZURE_CLIENT_ID           = module.base.agent_identity_client_id
    FOUNDRY_PROJECT_ENDPOINT  = module.base.foundry_project_endpoint
    AGENT_MODEL_ID            = "principal"
    AGENT_FAST_MODEL_ID       = "rapido"
    AZURE_STORAGE_ACCOUNT_URL = module.base.storage_account_url
    AGENT_CONTAINER           = module.base.storage_container
    QA_TRANSCRIBE             = "azure"
    QA_LANGUAGE               = var.qa_language
    SPEECH_ENDPOINT           = azurerm_cognitive_account.speech.endpoint
    QA_AUDIO_URI_PREFIX       = "${trimsuffix(module.base.storage_account_url, "/")}/${module.base.storage_container}"
    QA_RAW_URI_PREFIX         = "${trimsuffix(module.base.storage_account_url, "/")}/${module.base.storage_container}"
  }
}
