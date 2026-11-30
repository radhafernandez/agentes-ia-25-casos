# Acceso de personas al agente. Modelo completo y pasos: docs/identidad.md.
# Azure usa Microsoft Entra ID de forma nativa: asigne grupos de seguridad (id de objeto) y no usuarios sueltos.

variable "invoker_group_object_ids" {
  description = "Grupos de Entra ID que pueden usar el agente (Azure AI User en el recurso de Foundry)"
  type        = list(string)
  default     = []
}

variable "invoker_read_prefixes" {
  description = "Prefijos del contenedor que esos grupos pueden leer (ej. salidas para descargar). Vacío: solo usar el agente"
  type        = list(string)
  default     = []
}

resource "azurerm_role_assignment" "invoker" {
  for_each             = toset(var.invoker_group_object_ids)
  scope                = module.base.foundry_account_id
  role_definition_name = "Azure AI User"
  principal_id         = each.value
  principal_type       = "Group"
}

# Lectura limitada por prefijo con una condición ABAC sobre la ruta del blob
resource "azurerm_role_assignment" "invoker_read" {
  for_each             = length(var.invoker_read_prefixes) > 0 ? toset(var.invoker_group_object_ids) : toset([])
  scope                = "${module.base.storage_account_id}/blobServices/default/containers/${module.base.storage_container}"
  role_definition_name = "Storage Blob Data Reader"
  principal_id         = each.value
  principal_type       = "Group"
  condition_version    = "2.0"
  condition            = "((!(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read'})) OR (${join(" OR ", [for p in var.invoker_read_prefixes : "@Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith '${p}'"])}))"
}
