# Caso 23 en Azure: Azure AI Speech (transcripción por lotes con diarización, solo Entra ID), tareas programadas
# (Container Apps Jobs), Key Vault editorial para WordPress (el agente no tiene acceso) y rol de editor con ABAC.
# Valor del secreto: az keyvault secret set --vault-name <editorial_key_vault_name> -n wp-credentials --file <archivo>   (contenido: <json>)

variable "editor_group_object_ids" {
  description = "Grupos de Entra ID del equipo editorial"
  type        = list(string)
  default     = []
}

variable "secret_officer_object_ids" {
  description = "Quienes cargan y rotan la credencial de WordPress en el Key Vault editorial"
  type        = list(string)
  default     = []
}

variable "editor_allowed_ip_ranges" {
  description = "Rangos públicos desde los que los editores leen el Key Vault editorial (vacío: sin restricción de red)"
  type        = list(string)
  default     = []
}

variable "review_model_deployment" {
  description = "Deployment del revisor de fidelidad, distinto del redactor (vacío: el modelo rápido)"
  type        = string
  default     = ""
}

variable "image_tag" {
  description = "Tag de la imagen del agente en el ACR (la usan las tareas)"
  type        = string
  default     = "v1"
}

locals {
  name = "video-to-blog"
  video_env = merge({ TRANSCRIBE_PROVIDER = "azure", SPEECH_ENDPOINT = "https://${azurerm_cognitive_account.speech.custom_subdomain_name}.cognitiveservices.azure.com" },
  var.review_model_deployment == "" ? {} : { AGENT_REVIEW_MODEL_ID = var.review_model_deployment })
  job_env = merge({
    AGENT_CLOUD               = "azure"
    AGENT_ENV                 = var.env
    AZURE_CLIENT_ID           = module.base.agent_identity_client_id
    FOUNDRY_PROJECT_ENDPOINT  = module.base.foundry_project_endpoint
    AGENT_MODEL_ID            = "principal"
    AGENT_FAST_MODEL_ID       = "rapido"
    AZURE_STORAGE_ACCOUNT_URL = module.base.storage_account_url
    AGENT_CONTAINER           = module.base.storage_container
  }, local.video_env)
  # Los cron de Container Apps van en UTC: procesamiento cada 15 minutos; reporte el día 1 a las 07:00 de Santo Domingo
  jobs = {
    process = { action = "process", cron = "*/15 * * * *", timeout = 3600 }
    report  = { action = "report", cron = "0 11 1 * *", timeout = 900 }
  }
}

# ---------- Azure AI Speech ----------
resource "azurerm_cognitive_account" "speech" {
  name                  = "spch-${local.name}-${var.env}"
  resource_group_name   = module.base.resource_group_name
  location              = var.location
  kind                  = "SpeechServices"
  sku_name              = "S0"
  custom_subdomain_name = "spch-${local.name}-${var.env}-${substr(md5(var.subscription_id), 0, 6)}"
  local_auth_enabled    = false

  network_acls {
    default_action = "Allow" # hosted agent y tareas sin IP fija; autenticación solo con Entra ID
  }

  identity {
    type = "SystemAssigned"
  }
}

resource "azurerm_role_assignment" "agent_speech" {
  scope                = azurerm_cognitive_account.speech.id
  role_definition_name = "Cognitive Services Speech User"
  principal_id         = module.base.agent_identity_principal_id
}

# SAS de delegación de usuario (sin llaves de cuenta) para que Speech lea el audio
resource "azurerm_role_assignment" "agent_delegator" {
  scope                = module.base.storage_account_id
  role_definition_name = "Storage Blob Delegator"
  principal_id         = module.base.agent_identity_principal_id
}

# ---------- Tareas programadas ----------
module "process" {
  source                       = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                         = "video"
  env                          = var.env
  job                          = "process"
  location                     = var.location
  resource_group_name          = module.base.resource_group_name
  log_analytics_workspace_id   = module.base.log_analytics_workspace_id
  acr_id                       = azurerm_container_registry.acr.id
  acr_login_server             = azurerm_container_registry.acr.login_server
  image                        = "${azurerm_container_registry.acr.login_server}/video-to-blog:${var.image_tag}"
  identity_id                  = module.base.agent_identity_id
  identity_principal_id        = module.base.agent_identity_principal_id
  command                      = ["python", "-m", "agentkit.jobs", "video_agent", local.jobs.process.action, "{}"]
  cron                         = local.jobs.process.cron
  timeout_seconds              = local.jobs.process.timeout
  container_app_environment_id = ""
  create_acr_pull              = true
  environment                  = local.job_env
}

module "report" {
  source                       = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                         = "video"
  env                          = var.env
  job                          = "report"
  location                     = var.location
  resource_group_name          = module.base.resource_group_name
  log_analytics_workspace_id   = module.base.log_analytics_workspace_id
  acr_id                       = azurerm_container_registry.acr.id
  acr_login_server             = azurerm_container_registry.acr.login_server
  image                        = "${azurerm_container_registry.acr.login_server}/video-to-blog:${var.image_tag}"
  identity_id                  = module.base.agent_identity_id
  identity_principal_id        = module.base.agent_identity_principal_id
  command                      = ["python", "-m", "agentkit.jobs", "video_agent", local.jobs.report.action, "{}"]
  cron                         = local.jobs.report.cron
  timeout_seconds              = local.jobs.report.timeout
  container_app_environment_id = module.process.environment_id
  create_acr_pull              = false
  environment                  = local.job_env
}

# ---------- WordPress: Key Vault editorial, sin acceso del agente ----------
module "editorial_vault" {
  source                    = "../../../../../platform/infra/terraform/modules/azure-editorial-vault"
  name                      = local.name
  env                       = var.env
  location                  = var.location
  resource_group_name       = module.base.resource_group_name
  reader_group_object_ids   = var.editor_group_object_ids
  secret_officer_object_ids = var.secret_officer_object_ids
  allowed_ip_ranges         = var.editor_allowed_ip_ranges
}

# ---------- Editor: lee video/, escribe decisiones y borra al retirar autorizaciones (ABAC por ruta y prefijo) ----------
resource "azurerm_role_assignment" "editor" {
  for_each             = toset(var.editor_group_object_ids)
  scope                = "${module.base.storage_account_id}/blobServices/default/containers/${module.base.storage_container}"
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = each.value
  principal_type       = "Group"
  condition_version    = "2.0"
  condition            = "((!(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read'} AND NOT SubOperationMatches{'Blob.List'})) OR (@Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'video/')) AND ((!(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read'} AND SubOperationMatches{'Blob.List'})) OR (@Request[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:prefix] StringStartsWith 'video/')) AND ((!(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/write'}) AND !(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/add/action'}) AND !(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/delete'})) OR (@Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'video/state/' OR @Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'video/drafts/' OR @Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'video/out/' OR @Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'video/audit/' OR @Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'video/guest-review/' OR @Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'video/frames/' OR @Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'video/transcripts/' OR @Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'video/audio/'))"
}

output "speech_endpoint" { value = local.video_env.SPEECH_ENDPOINT }
output "editorial_key_vault_name" { value = module.editorial_vault.name }
output "editorial_key_vault_uri" { value = module.editorial_vault.uri }
output "hosted_agent_extra_env" {
  description = "Variables para register_hosted_agent.py (--extra-env por cada una)"
  value       = local.video_env
}
