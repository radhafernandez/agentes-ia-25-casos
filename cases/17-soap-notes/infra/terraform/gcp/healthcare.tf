# Cloud Healthcare API: dataset con CMEK y FHIR store R4. La cuenta de servicio del agente edita recursos FHIR solo en
# este almacén (lectura, búsqueda y creación de DocumentReference y borradores de órdenes al firmar). Requiere BAA con Google para PHI.
# Los registros de acceso a datos (DATA_READ/DATA_WRITE) quedan en Cloud Audit Logs.

resource "google_project_service_identity" "healthcare" {
  provider = google-beta
  project  = var.project_id
  service  = "healthcare.googleapis.com"
}

resource "google_kms_crypto_key_iam_member" "healthcare" {
  crypto_key_id = module.base.kms_key_id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:${google_project_service_identity.healthcare.email}"
}

resource "google_healthcare_dataset" "this" {
  name       = "soap-notes-${var.env}"
  location   = var.region
  time_zone  = "America/Santo_Domingo"
  depends_on = [google_kms_crypto_key_iam_member.healthcare]

  encryption_spec {
    kms_key_name = module.base.kms_key_id
  }
}

resource "google_healthcare_fhir_store" "this" {
  name                          = "fhir-${var.env}"
  dataset                       = google_healthcare_dataset.this.id
  version                       = "R4"
  enable_update_create          = true
  disable_referential_integrity = false
  enable_history_import         = false
  labels                        = { case = "17-soap-notes", env = var.env }
}

resource "google_healthcare_fhir_store_iam_member" "agent" {
  fhir_store_id = google_healthcare_fhir_store.this.id
  role          = "roles/healthcare.fhirResourceEditor"
  member        = "serviceAccount:${module.base.agent_service_account}"
}

resource "google_project_iam_audit_config" "healthcare" {
  project = var.project_id
  service = "healthcare.googleapis.com"
  audit_log_config {
    log_type = "DATA_READ"
  }
  audit_log_config {
    log_type = "DATA_WRITE"
  }
}

locals {
  fhir_base_url = "https://healthcare.googleapis.com/v1/${google_healthcare_fhir_store.this.id}/fhir"
}
