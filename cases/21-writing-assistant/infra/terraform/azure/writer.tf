# Caso 21 en Azure: rol de editor y secreto de WordPress en el Key Vault del caso (creado con la CLI para que su valor
# no quede en el estado): az keyvault secret set --vault-name <kv> -n wp-credentials --value '{"url":"https://...","user":"...","app_password":"..."}'
# El runtime no lee ese secreto: publicar lo hace el editor (scripts/editor.py) con su cuenta de Entra ID.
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

# Lectura solo del secreto de WordPress (alcance del secreto, no de todo el Key Vault)
resource "azurerm_role_assignment" "editor_wp_secret" {
  for_each             = var.publish_target == "wordpress" ? toset(var.editor_group_object_ids) : toset([])
  scope                = "${module.base.key_vault_id}/secrets/wp-credentials"
  role_definition_name = "Key Vault Secrets User"
  principal_id         = each.value
  principal_type       = "Group"
}

output "key_vault_uri" { value = module.base.key_vault_uri }
