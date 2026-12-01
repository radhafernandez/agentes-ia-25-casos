# Caso 21 en Google Cloud: modelo revisor, secreto de WordPress (sin valor en el estado) y rol de editor.
# Valor del secreto: gcloud secrets versions add writing-assistant-<env>-wordpress --data-file=<archivo>   (contenido: {"url":"https://...","user":"...","app_password":"..."})
# El runtime no recibe el secreto: publicar lo hace el editor (scripts/editor.py) con su identidad federada.

variable "review_model_id" {
  description = "Modelo del verificador de hechos, distinto del redactor (vacío: el modelo rápido)"
  type        = string
  default     = ""
}

variable "publish_target" {
  type    = string
  default = "local"
  validation {
    condition     = contains(["local", "wordpress"], var.publish_target)
    error_message = "publish_target: local o wordpress."
  }
}

variable "editor_members" {
  description = "Principales del equipo editorial (ej. principalSet://.../group/<id-grupo-entra>)"
  type        = list(string)
  default     = []
}

locals {
  writer_env = var.review_model_id == "" ? {} : { AGENT_REVIEW_MODEL_ID = var.review_model_id }
}

resource "google_project_service" "secretmanager" {
  count              = var.publish_target == "wordpress" ? 1 : 0
  service            = "secretmanager.googleapis.com"
  disable_on_destroy = false
}

resource "google_project_service_identity" "secretmanager" {
  count    = var.publish_target == "wordpress" ? 1 : 0
  provider = google-beta
  service  = "secretmanager.googleapis.com"
}

resource "google_kms_crypto_key_iam_member" "secretmanager" {
  count         = var.publish_target == "wordpress" ? 1 : 0
  crypto_key_id = module.base.kms_key_id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:${google_project_service_identity.secretmanager[0].email}"
}

resource "google_secret_manager_secret" "wordpress" {
  count     = var.publish_target == "wordpress" ? 1 : 0
  secret_id = "writing-assistant-${var.env}-wordpress"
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
  for_each  = var.publish_target == "wordpress" ? toset(var.editor_members) : toset([])
  secret_id = google_secret_manager_secret.wordpress[0].id
  role      = "roles/secretmanager.secretAccessor"
  member    = each.value
}

# Carpeta administrada writing/: el rol permite listar, leer y escribir dentro (una condición por prefijo no autoriza listar)
resource "google_storage_managed_folder" "editorial" {
  count         = length(var.editor_members) > 0 ? 1 : 0
  bucket        = module.base.bucket_name
  name          = "writing/"
  force_destroy = false
}

resource "google_storage_managed_folder_iam_member" "editor" {
  for_each       = toset(var.editor_members)
  bucket         = module.base.bucket_name
  managed_folder = google_storage_managed_folder.editorial[0].name
  role           = "roles/storage.objectUser"
  member         = each.value
}

output "wordpress_secret" { value = one(google_secret_manager_secret.wordpress[*].id) }
