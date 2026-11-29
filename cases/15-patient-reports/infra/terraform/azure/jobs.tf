# Resúmenes previos a consulta cada noche (23:00 UTC) con Container Apps Job y la identidad del agente.

module "previsit_batch" {
  source                     = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                       = "reports"
  env                        = var.env
  job                        = "previsit"
  location                   = var.location
  resource_group_name        = module.base.resource_group_name
  log_analytics_workspace_id = module.base.log_analytics_workspace_id
  acr_id                     = azurerm_container_registry.acr.id
  acr_login_server           = azurerm_container_registry.acr.login_server
  image                      = "${azurerm_container_registry.acr.login_server}/patient-reports:${var.image_tag}"
  identity_id                = module.base.agent_identity_id
  identity_principal_id      = module.base.agent_identity_principal_id
  command                    = ["python", "-m", "agentkit.jobs", "report_agent", "previsit_batch", jsonencode({ practitioner_ids = var.previsit_practitioners })]
  cron                       = "0 23 * * *"
  environment = {
    AGENT_CLOUD               = "azure"
    AZURE_CLIENT_ID           = module.base.agent_identity_client_id
    FOUNDRY_PROJECT_ENDPOINT  = module.base.foundry_project_endpoint
    AGENT_MODEL_ID            = "principal"
    AGENT_FAST_MODEL_ID       = "rapido"
    AZURE_STORAGE_ACCOUNT_URL = module.base.storage_account_url
    AGENT_CONTAINER           = module.base.storage_container
    FHIR_SOURCE               = "azure"
    FHIR_BASE_URL             = local.fhir_base_url
    AGENT_OCR                 = "docintel"
    DOCINTEL_ENDPOINT         = data.azurerm_cognitive_account.foundry.endpoint
  }
}
