# Caso 20 en Azure: variables del agente y tareas en Container Apps Jobs con la identidad administrada del agente.
# Secretos en el Key Vault del caso, creados con la CLI para que su valor no quede en el estado de Terraform:
#   az keyvault secret set --vault-name <kv> -n lead-crm --file <archivo>   (contenido: <token o JSON>)
#   az keyvault secret set --vault-name <kv> -n lead-enrichment --file <archivo>   (contenido: <llave>)
# La identidad del agente ya tiene Key Vault Secrets User en ese Key Vault (módulo base).
# Dynamics 365: sin secreto, con la identidad administrada registrada como usuario de aplicación en Dataverse (README).

variable "crm_provider" {
  description = "CRM de origen: local (ejemplo), hubspot, salesforce o dynamics"
  type        = string
  default     = "local"
  validation {
    condition     = contains(["local", "hubspot", "salesforce", "dynamics"], var.crm_provider)
    error_message = "crm_provider: local, hubspot, salesforce o dynamics."
  }
}

variable "dynamics_url" {
  type    = string
  default = ""
}

variable "dynamics_use_secret" {
  description = "Dynamics con credencial de aplicación en Key Vault (false: identidad administrada del agente)"
  type        = bool
  default     = false
}

variable "enrichment_provider" {
  type    = string
  default = "local"
  validation {
    condition     = contains(["local", "http"], var.enrichment_provider)
    error_message = "enrichment_provider: local o http."
  }
}

variable "enrichment_url" {
  type    = string
  default = ""
}

variable "alert_webhook_url" {
  type    = string
  default = ""
}

variable "image_tag" {
  description = "Tag de la imagen del agente en el ACR (la usan las tareas)"
  type        = string
  default     = "v1"
}

locals {
  crm_secret_name = { hubspot = "HUBSPOT_TOKEN", salesforce = "SALESFORCE_CREDENTIALS", dynamics = "DYNAMICS_CREDENTIALS" }
  crm_uses_secret = var.crm_provider != "local" && (var.crm_provider != "dynamics" || var.dynamics_use_secret)
  lead_env = merge(
    {
      CRM_PROVIDER        = var.crm_provider
      DYNAMICS_URL        = var.dynamics_url
      ENRICHMENT_PROVIDER = var.enrichment_provider
      ENRICHMENT_URL      = var.enrichment_url
      ALERT_WEBHOOK_URL   = var.alert_webhook_url
      KEY_VAULT_URI       = module.base.key_vault_uri
    },
    local.crm_uses_secret ? { "${local.crm_secret_name[var.crm_provider]}_SECRET_ID" = "lead-crm" } : {},
    var.enrichment_provider == "http" ? { ENRICHMENT_API_KEY_SECRET_ID = "lead-enrichment" } : {},
  )
  job_env = merge({
    AGENT_CLOUD               = "azure"
    AGENT_ENV                 = var.env
    AZURE_CLIENT_ID           = module.base.agent_identity_client_id
    FOUNDRY_PROJECT_ENDPOINT  = module.base.foundry_project_endpoint
    AGENT_MODEL_ID            = "principal"
    AGENT_FAST_MODEL_ID       = "rapido"
    AZURE_STORAGE_ACCOUNT_URL = module.base.storage_account_url
    AGENT_CONTAINER           = module.base.storage_container
  }, local.lead_env)
  jobs = {
    score   = { action = "score_pending", cron = "*/15 * * * *" }
    train   = { action = "train", cron = "0 3 1 * *" }
    monitor = { action = "monitor", cron = "0 11 * * *" }
  }
}

module "score" {
  source                       = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                         = "leads"
  env                          = var.env
  job                          = "score"
  location                     = var.location
  resource_group_name          = module.base.resource_group_name
  log_analytics_workspace_id   = module.base.log_analytics_workspace_id
  acr_id                       = azurerm_container_registry.acr.id
  acr_login_server             = azurerm_container_registry.acr.login_server
  image                        = "${azurerm_container_registry.acr.login_server}/lead-scoring:${var.image_tag}"
  identity_id                  = module.base.agent_identity_id
  identity_principal_id        = module.base.agent_identity_principal_id
  command                      = ["python", "-m", "agentkit.jobs", "lead_agent", local.jobs.score.action, "{}"]
  cron                         = local.jobs.score.cron
  container_app_environment_id = ""
  create_acr_pull              = true
  environment                  = local.job_env
}

module "train" {
  source                       = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                         = "leads"
  env                          = var.env
  job                          = "train"
  location                     = var.location
  resource_group_name          = module.base.resource_group_name
  log_analytics_workspace_id   = module.base.log_analytics_workspace_id
  acr_id                       = azurerm_container_registry.acr.id
  acr_login_server             = azurerm_container_registry.acr.login_server
  image                        = "${azurerm_container_registry.acr.login_server}/lead-scoring:${var.image_tag}"
  identity_id                  = module.base.agent_identity_id
  identity_principal_id        = module.base.agent_identity_principal_id
  command                      = ["python", "-m", "agentkit.jobs", "lead_agent", local.jobs.train.action, "{}"]
  cron                         = local.jobs.train.cron
  container_app_environment_id = module.score.environment_id
  create_acr_pull              = false
  environment                  = local.job_env
}

module "monitor" {
  source                       = "../../../../../platform/infra/terraform/modules/azure-agent-job"
  name                         = "leads"
  env                          = var.env
  job                          = "monitor"
  location                     = var.location
  resource_group_name          = module.base.resource_group_name
  log_analytics_workspace_id   = module.base.log_analytics_workspace_id
  acr_id                       = azurerm_container_registry.acr.id
  acr_login_server             = azurerm_container_registry.acr.login_server
  image                        = "${azurerm_container_registry.acr.login_server}/lead-scoring:${var.image_tag}"
  identity_id                  = module.base.agent_identity_id
  identity_principal_id        = module.base.agent_identity_principal_id
  command                      = ["python", "-m", "agentkit.jobs", "lead_agent", local.jobs.monitor.action, "{}"]
  cron                         = local.jobs.monitor.cron
  container_app_environment_id = module.score.environment_id
  create_acr_pull              = false
  environment                  = local.job_env
}

output "hosted_agent_extra_env" {
  description = "Variables para register_hosted_agent.py (--extra-env por cada una)"
  value       = local.lead_env
}

output "key_vault_uri" { value = module.base.key_vault_uri }

# Dueño del modelo: publica candidatos con scripts/promote_model.py usando su cuenta de Entra ID (el agente no puede).
variable "model_owner_group_object_ids" {
  description = "Grupos de Entra ID que publican modelos"
  type        = list(string)
  default     = []
}

resource "azurerm_role_assignment" "model_owner" {
  for_each             = toset(var.model_owner_group_object_ids)
  scope                = "${module.base.storage_account_id}/blobServices/default/containers/${module.base.storage_container}"
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = each.value
  principal_type       = "Group"
  condition_version    = "2.0"
  condition            = "((!(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read'} AND NOT SubOperationMatches{'Blob.List'}) AND !(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/write'}) AND !(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/add/action'}) AND !(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/delete'})) OR (@Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'leads/models/' OR @Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'leads/audit/')) AND ((!(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read'} AND SubOperationMatches{'Blob.List'})) OR (@Request[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:prefix] StringStartsWith 'leads/models/' OR @Request[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:prefix] StringStartsWith 'leads/audit/'))"
}
