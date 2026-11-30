# Precalificación (opcional, requiere aprobación de ética): FHIR Data Reader en el servicio FHIR de la HCE.

resource "azurerm_role_assignment" "agent_fhir_read" {
  count                = var.fhir_service_id == "" ? 0 : 1
  scope                = var.fhir_service_id
  role_definition_name = "FHIR Data Reader"
  principal_id         = module.base.agent_identity_principal_id
}
