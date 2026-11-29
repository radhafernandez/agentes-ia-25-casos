# Ingesta de Security Command Center: notificación -> Pub/Sub (CMEK) -> suscripción a Cloud Storage
# (security/alerts/raw/scc/). Requiere organization_id y permiso roles/securitycenter.notificationConfigEditor.

data "google_project" "this" {}

locals {
  scc_enabled = var.organization_id != ""
  pubsub_sa   = "serviceAccount:service-${data.google_project.this.number}@gcp-sa-pubsub.iam.gserviceaccount.com"
}

resource "google_project_service" "scc" {
  count              = local.scc_enabled ? 1 : 0
  service            = "securitycenter.googleapis.com"
  disable_on_destroy = false
}

resource "google_kms_crypto_key_iam_member" "pubsub" {
  count         = local.scc_enabled ? 1 : 0
  crypto_key_id = module.base.kms_key_id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = local.pubsub_sa
}

resource "google_pubsub_topic" "scc" {
  count        = local.scc_enabled ? 1 : 0
  name         = "infosec-${var.env}-scc"
  kms_key_name = module.base.kms_key_id
  depends_on   = [google_kms_crypto_key_iam_member.pubsub]
}

resource "google_scc_notification_config" "agent" {
  count        = local.scc_enabled ? 1 : 0
  config_id    = "infosec-${var.env}"
  organization = var.organization_id
  description  = "Hallazgos activos hacia el agente de seguridad"
  pubsub_topic = google_pubsub_topic.scc[0].id
  streaming_config {
    filter = var.scc_filter
  }
  depends_on = [google_project_service.scc]
}

resource "google_storage_bucket_iam_member" "pubsub_writer" {
  for_each = local.scc_enabled ? toset(["roles/storage.objectCreator", "roles/storage.legacyBucketReader"]) : toset([])
  bucket   = module.base.bucket_name
  role     = each.value
  member   = local.pubsub_sa
}

resource "google_pubsub_subscription" "scc_to_gcs" {
  count = local.scc_enabled ? 1 : 0
  name  = "infosec-${var.env}-scc-gcs"
  topic = google_pubsub_topic.scc[0].id

  cloud_storage_config {
    bucket                   = module.base.bucket_name
    filename_prefix          = "security/alerts/raw/scc/scc-"
    filename_datetime_format = "YYYY-MM-DD/hh_mm_ssZ"
    max_duration             = "300s"
    max_bytes                = 10000000
  }

  depends_on = [google_storage_bucket_iam_member.pubsub_writer]
}

variable "organization_id" {
  description = "ID numérico de la organización para Security Command Center (vacío: sin ingesta de SCC)"
  type        = string
  default     = ""
}

variable "scc_filter" {
  type    = string
  default = "state = \"ACTIVE\" AND severity != \"LOW\""
}
