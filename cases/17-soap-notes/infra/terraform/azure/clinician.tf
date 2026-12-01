# Rol clínico: el médico firman o rechazan notas (la firma borra el audio de la consulta) con scripts/clinician.py y su cuenta de Entra ID.
# La firma no es herramienta ni acción del agente. Cargue config/profesionales.json (identidad -> Practitioner).
variable "clinician_group_object_ids" {
  description = "Grupos de Entra ID del equipo clínico que firma"
  type        = list(string)
  default     = []
}

# Blob: leer y escribir en soap/, leer solo el mapa de profesionales (ABAC por ruta y por prefijo al listar)
resource "azurerm_role_assignment" "clinician_storage" {
  for_each             = toset(var.clinician_group_object_ids)
  scope                = "${module.base.storage_account_id}/blobServices/default/containers/${module.base.storage_container}"
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = each.value
  principal_type       = "Group"
  condition_version    = "2.0"
  condition            = "((!(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read'} AND NOT SubOperationMatches{'Blob.List'})) OR (@Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'soap/' OR @Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringEquals 'config/profesionales.json')) AND ((!(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/write'}) AND !(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/add/action'}) AND !(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/delete'})) OR (@Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith 'soap/')) AND ((!(ActionMatches{'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read'} AND SubOperationMatches{'Blob.List'})) OR (@Request[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:prefix] StringStartsWith 'soap/'))"
}

# FHIR: leer y escribir recursos (FHIR Data Writer no permite el borrado definitivo)
resource "azurerm_role_assignment" "clinician_fhir" {
  for_each             = toset(var.clinician_group_object_ids)
  scope                = azurerm_healthcare_fhir_service.this.id
  role_definition_name = "FHIR Data Writer"
  principal_id         = each.value
  principal_type       = "Group"
}
