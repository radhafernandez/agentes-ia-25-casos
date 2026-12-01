# Caso 21 en Azure: rol de editor y secreto de WordPress en un Key Vault editorial sin acceso del agente (el valor se
# carga con la CLI para que no quede en el estado): az keyvault secret set --vault-name <editorial_key_vault_name> -n wp-credentials --file <archivo>   (contenido: {"url":"https://...","user":"...","app_password":"..."})
# El agente no puede leer ese secreto: publicar lo hace el editor (scripts/editor.py) con su cuenta de Entra ID.
# Modelo revisor: --extra-env AGENT_REVIEW_MODEL_ID=<implementación> al registrar el hosted agent.

variable "editor_group_object_ids" {
  description = "Grupos de Entra ID del equipo editorial"
  type        = list(string)
  default     = []
}

variable "publish_target" {
  type    = string
  default = "local"
  validation {
    condition     = contains(["local", "wordpress"], var.publish_target)
    error_message = "publish_target: local o wordpress."
  }
}

resource "azurerm_role_assignment" "editor_storage" {
  for_each             = toset(var.editor_group_object_ids)
  scope                = "${module.base.storage_account_id}/blobServices/default/containers/${module.base.storage_container}"
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = each.value
  principal_type       = "Group"
  condition_version    = "2.0"
  condition            = "((!(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read'} AND NOT SubOperationMatches{'Blob.List'}) AND !(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/write'}) AND !(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/add/action'}) AND !(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/delete'})) OR (@Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'writing/')) AND ((!(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read'} AND SubOperationMatches{'Blob.List'})) OR (@Request[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:prefix] StringStartsWith 'writing/'))"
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

# Key Vault editorial: la identidad del agente lee todos los secretos del Key Vault del caso, por eso la credencial de
# WordPress vive en un vault aparte donde solo el equipo editorial tiene rol de lectura.
module "editorial_vault" {
  source                    = "../../../../../platform/infra/terraform/modules/azure-editorial-vault"
  count                     = var.publish_target == "wordpress" ? 1 : 0
  name                      = "writing-assistant"
  env                       = var.env
  location                  = var.location
  resource_group_name       = module.base.resource_group_name
  reader_group_object_ids   = var.editor_group_object_ids
  secret_officer_object_ids = var.secret_officer_object_ids
  allowed_ip_ranges         = var.editor_allowed_ip_ranges
}

output "editorial_key_vault_name" { value = one(module.editorial_vault[*].name) }
output "editorial_key_vault_uri" { value = one(module.editorial_vault[*].uri) }
