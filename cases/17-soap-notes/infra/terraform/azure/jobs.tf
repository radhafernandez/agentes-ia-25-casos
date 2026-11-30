# Cada 15 minutos: borradores de consultas transcritas.
module "process" {
  source                       = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                         = "soap"
  env                          = var.env
  job                          = "process"
  location                     = var.location
  resource_group_name          = module.base.resource_group_name
  log_analytics_workspace_id   = module.base.log_analytics_workspace_id
  acr_id                       = azurerm_container_registry.acr.id
  acr_login_server             = azurerm_container_registry.acr.login_server
  image                        = "${azurerm_container_registry.acr.login_server}/soap-notes:${var.image_tag}"
  identity_id                  = module.base.agent_identity_id
  identity_principal_id        = module.base.agent_identity_principal_id
  command                      = ["python", "-m", "agentkit.jobs", "soap_agent", "process", "{}"]
  cron                         = "*/15 * * * *"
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
    SOAP_TRANSCRIBE           = "azure"
    SOAP_LANGUAGE             = var.soap_language
    SPEECH_ENDPOINT           = azurerm_cognitive_account.speech.endpoint
    SOAP_URI_PREFIX           = "${trimsuffix(module.base.storage_account_url, "/")}/${module.base.storage_container}"
    FHIR_SOURCE               = "azure"
    FHIR_BASE_URL             = local.fhir_base_url
  }
}

# Diario (07:00 UTC): purga de audio vencido.
module "purge_audio" {
  source                       = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                         = "soap"
  env                          = var.env
  job                          = "purge"
  location                     = var.location
  resource_group_name          = module.base.resource_group_name
  log_analytics_workspace_id   = module.base.log_analytics_workspace_id
  acr_id                       = azurerm_container_registry.acr.id
  acr_login_server             = azurerm_container_registry.acr.login_server
  image                        = "${azurerm_container_registry.acr.login_server}/soap-notes:${var.image_tag}"
  identity_id                  = module.base.agent_identity_id
  identity_principal_id        = module.base.agent_identity_principal_id
  command                      = ["python", "-m", "agentkit.jobs", "soap_agent", "purge_audio", "{}"]
  cron                         = "0 7 * * *"
  container_app_environment_id = module.process.environment_id
  create_acr_pull              = false
  environment = {
    AGENT_CLOUD               = "azure"
    AZURE_CLIENT_ID           = module.base.agent_identity_client_id
    FOUNDRY_PROJECT_ENDPOINT  = module.base.foundry_project_endpoint
    AGENT_MODEL_ID            = "principal"
    AGENT_FAST_MODEL_ID       = "rapido"
    AZURE_STORAGE_ACCOUNT_URL = module.base.storage_account_url
    AGENT_CONTAINER           = module.base.storage_container
    SOAP_TRANSCRIBE           = "azure"
    SOAP_LANGUAGE             = var.soap_language
    SPEECH_ENDPOINT           = azurerm_cognitive_account.speech.endpoint
    SOAP_URI_PREFIX           = "${trimsuffix(module.base.storage_account_url, "/")}/${module.base.storage_container}"
    FHIR_SOURCE               = "azure"
    FHIR_BASE_URL             = local.fhir_base_url
  }
}
