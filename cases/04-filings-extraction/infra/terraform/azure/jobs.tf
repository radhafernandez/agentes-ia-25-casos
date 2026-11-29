# OCR (Document Intelligence de la cuenta AIServices) y extracción programada con Container Apps Job.

resource "azurerm_role_assignment" "agent_docintel" {
  scope                = module.base.foundry_account_id
  role_definition_name = "Cognitive Services User"
  principal_id         = module.base.agent_identity_principal_id
}

module "batch" {
  source                     = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                       = "filings"
  env                        = var.env
  job                        = "batch"
  location                   = var.location
  resource_group_name        = module.base.resource_group_name
  log_analytics_workspace_id = module.base.log_analytics_workspace_id
  acr_id                     = azurerm_container_registry.acr.id
  acr_login_server           = azurerm_container_registry.acr.login_server
  image                      = "${azurerm_container_registry.acr.login_server}/filings-extraction:${var.image_tag}"
  identity_id                = module.base.agent_identity_id
  identity_principal_id      = module.base.agent_identity_principal_id
  command                    = ["python", "-m", "agentkit.jobs", "filings_agent", "batch_extract"]
  cron                       = var.batch_cron
  environment = {
    AGENT_CLOUD               = "azure"
    AZURE_CLIENT_ID           = module.base.agent_identity_client_id
    FOUNDRY_PROJECT_ENDPOINT  = module.base.foundry_project_endpoint
    AGENT_MODEL_ID            = "principal"
    AGENT_FAST_MODEL_ID       = "rapido"
    AZURE_STORAGE_ACCOUNT_URL = module.base.storage_account_url
    AGENT_CONTAINER           = module.base.storage_container
    AGENT_OCR                 = "docintel"
    DOCINTEL_ENDPOINT         = data.azurerm_cognitive_account.foundry.endpoint
    SEC_USER_AGENT            = var.sec_user_agent
    EDGAR_SOURCE              = var.edgar_source
  }
}

variable "image_tag" {
  type    = string
  default = "local"
}

variable "sec_user_agent" {
  description = "Empresa y correo de contacto exigidos por la SEC"
  type        = string
}

variable "edgar_source" {
  type    = string
  default = "sec"
}

variable "batch_cron" {
  description = "Cron en UTC (23:00 UTC = 7:00 p. m. en Nueva York en horario de verano)"
  type        = string
  default     = "0 23 * * 1-5"
}
