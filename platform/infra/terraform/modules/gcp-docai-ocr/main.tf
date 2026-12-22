# Procesador OCR de Document AI con clave CMEK en la misma ubicación multirregión (us o eu).

terraform {
  required_version = ">= 1.7"
  required_providers {
    google = { source = "hashicorp/google", version = ">= 7.0, < 9.0" }
  }
}

data "google_project" "this" {}

resource "google_kms_key_ring" "docai" {
  name     = "${var.name}-docai-${var.env}"
  location = var.location
}

resource "google_kms_crypto_key" "docai" {
  name            = "docai"
  key_ring        = google_kms_key_ring.docai.id
  rotation_period = "7776000s"
  lifecycle {
    prevent_destroy = true
  }
}

# Document AI Core Service Agent (se crea al habilitar documentai.googleapis.com)
resource "google_kms_crypto_key_iam_member" "docai" {
  crypto_key_id = google_kms_crypto_key.docai.id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:service-${data.google_project.this.number}@gcp-sa-prod-dai-core.iam.gserviceaccount.com"
}

resource "google_document_ai_processor" "ocr" {
  location     = var.location
  display_name = "${var.name}-ocr-${var.env}"
  type         = "OCR_PROCESSOR"
  kms_key_name = google_kms_crypto_key.docai.id
  depends_on   = [google_kms_crypto_key_iam_member.docai]
}
