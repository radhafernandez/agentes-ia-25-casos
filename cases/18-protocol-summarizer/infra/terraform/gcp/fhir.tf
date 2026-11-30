# Precalificación (opcional, requiere aprobación de ética): lectura del FHIR store de la HCE.

resource "google_healthcare_fhir_store_iam_member" "agent_read" {
  count         = var.fhir_store_id == "" ? 0 : 1
  fhir_store_id = var.fhir_store_id
  role          = "roles/healthcare.fhirResourceReader"
  member        = "serviceAccount:${module.base.agent_service_account}"
}
