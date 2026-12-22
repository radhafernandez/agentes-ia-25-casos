# Base común para un agente en Google Cloud: APIs, cifrado CMEK, almacenamiento,
# imágenes, cuenta de servicio con mínimo privilegio y observabilidad.

terraform {
  required_version = ">= 1.7"
  required_providers {
    google      = { source = "hashicorp/google", version = ">= 7.0, < 9.0" }
    google-beta = { source = "hashicorp/google-beta", version = ">= 7.0, < 9.0" }
  }
}

data "google_project" "this" { project_id = var.project_id }

locals {
  prefix = "${var.name}-${var.env}"
  labels = merge({ project = var.name, env = var.env, managed_by = "terraform" }, var.labels)
  apis = concat([
    "aiplatform.googleapis.com",
    "storage.googleapis.com",
    "artifactregistry.googleapis.com",
    "cloudkms.googleapis.com",
    "secretmanager.googleapis.com",
    "logging.googleapis.com",
    "cloudtrace.googleapis.com",
    "iam.googleapis.com",
  ], var.extra_apis)
}

resource "google_project_service" "apis" {
  for_each           = toset(local.apis)
  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

# ---------- Cifrado CMEK ----------
resource "google_kms_key_ring" "this" {
  project    = var.project_id
  name       = local.prefix
  location   = var.region
  depends_on = [google_project_service.apis]
}

resource "google_kms_crypto_key" "this" {
  name            = local.prefix
  key_ring        = google_kms_key_ring.this.id
  rotation_period = "7776000s" # 90 días
  labels          = local.labels
  # Las llaves KMS de Google no se borran de inmediato; se protege contra eliminación accidental.
  lifecycle { prevent_destroy = true }
}

# Agentes de servicio de Storage y Vertex AI pueden usar la llave
resource "google_project_service_identity" "aiplatform" {
  provider = google-beta
  project  = var.project_id
  service  = "aiplatform.googleapis.com"
}

resource "google_kms_crypto_key_iam_member" "storage_sa" {
  crypto_key_id = google_kms_crypto_key.this.id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:service-${data.google_project.this.number}@gs-project-accounts.iam.gserviceaccount.com"
}

resource "google_kms_crypto_key_iam_member" "aiplatform_sa" {
  crypto_key_id = google_kms_crypto_key.this.id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:${google_project_service_identity.aiplatform.email}"
}

# ---------- Almacenamiento ----------
resource "google_storage_bucket" "data" {
  project                     = var.project_id
  name                        = "${local.prefix}-${data.google_project.this.number}"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = var.env != "prod"
  labels                      = local.labels

  versioning { enabled = true }
  encryption { default_kms_key_name = google_kms_crypto_key.this.id }

  dynamic "logging" {
    for_each = var.access_log_bucket == "" ? [] : [1]
    content {
      log_bucket        = var.access_log_bucket
      log_object_prefix = "${local.prefix}/"
    }
  }

  lifecycle_rule {
    condition {
      num_newer_versions = 5
      with_state         = "ARCHIVED"
    }
    action { type = "Delete" }
  }

  depends_on = [google_kms_crypto_key_iam_member.storage_sa]
}

# ---------- Imágenes ----------
resource "google_artifact_registry_repository" "agent" {
  project       = var.project_id
  location      = var.region
  repository_id = local.prefix
  format        = "DOCKER"
  kms_key_name  = google_kms_crypto_key.this.id
  labels        = local.labels
  depends_on    = [google_project_service.apis]
}

# ---------- Identidad del agente ----------
resource "google_service_account" "agent" {
  project      = var.project_id
  account_id   = substr("${local.prefix}-agent", 0, 30)
  display_name = "Agente ${local.prefix}"
}

resource "google_project_iam_member" "agent_roles" {
  for_each = toset(concat([
    "roles/aiplatform.user",
    "roles/logging.logWriter",
    "roles/cloudtrace.agent",
    "roles/monitoring.metricWriter",
  ], var.extra_agent_roles))
  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.agent.email}"
}

resource "google_storage_bucket_iam_member" "agent_data" {
  bucket = google_storage_bucket.data.name
  role   = "roles/storage.objectUser"
  member = "serviceAccount:${google_service_account.agent.email}"
}

resource "google_artifact_registry_repository_iam_member" "agent_reader" {
  project    = var.project_id
  location   = var.region
  repository = google_artifact_registry_repository.agent.repository_id
  role       = "roles/artifactregistry.reader"
  member     = "serviceAccount:${google_service_account.agent.email}"
}

# ---------- Model Armor (filtro de inyección y datos sensibles) ----------
resource "google_model_armor_template" "this" {
  count       = var.enable_model_armor ? 1 : 0
  project     = var.project_id
  location    = var.region
  template_id = local.prefix

  filter_config {
    pi_and_jailbreak_filter_settings {
      filter_enforcement = "ENABLED"
      confidence_level   = "MEDIUM_AND_ABOVE"
    }
    sdp_settings {
      basic_config { filter_enforcement = "ENABLED" }
    }
  }
}
