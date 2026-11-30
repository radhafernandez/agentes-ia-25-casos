# Speech-to-Text v2 (Chirp) en lote. El agente inicia los trabajos con su cuenta de servicio; el agente de servicio de
# Speech lee soap/audio/ y escribe soap/raw/gcp/ en el bucket del caso (condiciones IAM por prefijo) y usa la llave CMEK.

resource "google_project_service_identity" "speech" {
  provider = google-beta
  project  = var.project_id
  service  = "speech.googleapis.com"
}

resource "google_storage_bucket_iam_member" "speech_read" {
  bucket = module.base.bucket_name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_project_service_identity.speech.email}"
  condition {
    title      = "solo-audio-consultas"
    expression = "resource.name.startsWith(\"projects/_/buckets/${module.base.bucket_name}/objects/soap/audio/\")"
  }
}

resource "google_storage_bucket_iam_member" "speech_write" {
  bucket = module.base.bucket_name
  role   = "roles/storage.objectCreator"
  member = "serviceAccount:${google_project_service_identity.speech.email}"
  condition {
    title      = "solo-transcripciones"
    expression = "resource.name.startsWith(\"projects/_/buckets/${module.base.bucket_name}/objects/soap/raw/gcp/\")"
  }
}

resource "google_kms_crypto_key_iam_member" "speech" {
  crypto_key_id = module.base.kms_key_id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:${google_project_service_identity.speech.email}"
}
