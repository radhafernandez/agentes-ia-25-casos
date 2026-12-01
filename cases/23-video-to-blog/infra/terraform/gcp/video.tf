# Caso 23 en Google Cloud: Speech-to-Text v2 (Chirp 3 con diarización) con permisos mínimos para su agente de servicio,
# tareas programadas, secreto de WordPress (solo el editor lo lee) y carpeta administrada del editor.

variable "speech_location" {
  description = "Ubicación de Speech-to-Text v2 para Chirp 3 (us o eu)"
  type        = string
  default     = "us"
}

variable "review_model_id" {
  description = "Modelo del revisor de fidelidad, distinto del redactor (vacío: el modelo rápido)"
  type        = string
  default     = ""
}

variable "publish_wordpress" {
  type    = bool
  default = false
}

variable "editor_members" {
  description = "Principales del equipo editorial (ej. principalSet://.../group/<id-grupo-entra>)"
  type        = list(string)
  default     = []
}

variable "schedule_timezone" {
  type    = string
  default = "America/Santo_Domingo"
}

locals {
  video_env = merge({ TRANSCRIBE_PROVIDER = "gcp", SPEECH_LOCATION = var.speech_location },
  var.review_model_id == "" ? {} : { AGENT_REVIEW_MODEL_ID = var.review_model_id })
}

# El agente de servicio de Speech lee solo el audio y escribe solo la salida de la transcripción (lee y crea objetos
# por nombre, sin listar: la condición por prefijo basta).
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
    title      = "solo-audio"
    expression = "resource.name.startsWith(\"projects/_/buckets/${module.base.bucket_name}/objects/video/audio/\")"
  }
}

resource "google_storage_bucket_iam_member" "speech_write" {
  bucket = module.base.bucket_name
  role   = "roles/storage.objectCreator"
  member = "serviceAccount:${google_project_service_identity.speech.email}"
  condition {
    title      = "solo-transcripciones"
    expression = "resource.name.startsWith(\"projects/_/buckets/${module.base.bucket_name}/objects/video/raw/gcp/\")"
  }
}

resource "google_kms_crypto_key_iam_member" "speech" {
  crypto_key_id = module.base.kms_key_id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:${google_project_service_identity.speech.email}"
}

# ---------- Tareas programadas (mensajes al agente: process_pending cada 15 minutos y monthly_report) ----------
module "process" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "video"
  env                 = var.env
  job                 = "process"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta process_pending y devuelve el resultado sin comentarios. No apruebes ni publiques."
  schedule            = "*/15 * * * *"
  time_zone           = var.schedule_timezone
}

module "report" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "video"
  env                 = var.env
  job                 = "report"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta monthly_report con month=anterior y devuelve el resultado sin comentarios."
  schedule            = "0 7 1 * *"
  time_zone           = var.schedule_timezone
}

# ---------- WordPress: el secreto lo lee solo el editor ----------
resource "google_project_service" "secretmanager" {
  count              = var.publish_wordpress ? 1 : 0
  service            = "secretmanager.googleapis.com"
  disable_on_destroy = false
}

resource "google_project_service_identity" "secretmanager" {
  count    = var.publish_wordpress ? 1 : 0
  provider = google-beta
  service  = "secretmanager.googleapis.com"
}

resource "google_kms_crypto_key_iam_member" "secretmanager" {
  count         = var.publish_wordpress ? 1 : 0
  crypto_key_id = module.base.kms_key_id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:${google_project_service_identity.secretmanager[0].email}"
}

resource "google_secret_manager_secret" "wordpress" {
  count     = var.publish_wordpress ? 1 : 0
  secret_id = "video-to-blog-${var.env}-wordpress"
  replication {
    user_managed {
      replicas {
        location = var.region
        customer_managed_encryption {
          kms_key_name = module.base.kms_key_id
        }
      }
    }
  }
  depends_on = [google_project_service.secretmanager, google_kms_crypto_key_iam_member.secretmanager]
}

resource "google_secret_manager_secret_iam_member" "editor" {
  for_each  = var.publish_wordpress ? toset(var.editor_members) : toset([])
  secret_id = google_secret_manager_secret.wordpress[0].id
  role      = "roles/secretmanager.secretAccessor"
  member    = each.value
}

# ---------- Editor: carpeta administrada video/ (listar, leer, escribir y borrar dentro) ----------
resource "google_storage_managed_folder" "editorial" {
  count         = length(var.editor_members) > 0 ? 1 : 0
  bucket        = module.base.bucket_name
  name          = "video/"
  force_destroy = false
}

resource "google_storage_managed_folder_iam_member" "editor" {
  for_each       = toset(var.editor_members)
  bucket         = module.base.bucket_name
  managed_folder = google_storage_managed_folder.editorial[0].name
  role           = "roles/storage.objectUser"
  member         = each.value
}

output "wordpress_secret_id" { value = one(google_secret_manager_secret.wordpress[*].secret_id) }
