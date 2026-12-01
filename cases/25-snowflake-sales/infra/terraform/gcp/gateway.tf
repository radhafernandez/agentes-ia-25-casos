# Gateway del asistente en Cloud Run, con su propia cuenta de servicio (distinta de la del agente). Cada solicitud
# /api/* trae un token de Microsoft Entra ID para el recurso de Snowflake: la aplicación lo valida y lo reenvía a Cortex
# Agents, donde Snowflake aplica el usuario, el rol y el acceso por fila. No llama modelos ni guarda secretos de Snowflake.
# La invocación es pública porque Teams y la web no presentan un token de Google; en producción, ponga un balanceador
# externo con Cloud Armor delante (límite de tasa y reglas preconfiguradas).

resource "google_project_service" "run" {
  service            = "run.googleapis.com"
  disable_on_destroy = false
}

resource "google_service_account" "gateway" {
  account_id   = substr("snowflake-sales-${var.env}-gw", 0, 30)
  display_name = "Gateway del asistente de ventas sobre Snowflake (${var.env})"
}

# Carpeta administrada snow/: preguntas, auditoría, comentarios, acciones; lee configuración y resúmenes semanales
resource "google_storage_managed_folder" "sales" {
  bucket        = module.base.bucket_name
  name          = "snow/"
  force_destroy = false
}

resource "google_storage_managed_folder_iam_member" "gateway" {
  bucket         = module.base.bucket_name
  managed_folder = google_storage_managed_folder.sales.name
  role           = "roles/storage.objectUser"
  member         = "serviceAccount:${google_service_account.gateway.email}"
}

resource "google_cloud_run_v2_service" "gateway" {
  name                = "snowflake-sales-${var.env}-gateway"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = var.env == "prod"

  template {
    service_account                  = google_service_account.gateway.email
    encryption_key                   = module.base.kms_key_id
    timeout                          = "120s"
    max_instance_request_concurrency = 8
    scaling {
      min_instance_count = var.env == "prod" ? 1 : 0
      max_instance_count = var.gateway_max_instances
    }
    containers {
      image = "${module.base.artifact_registry}/gateway:${var.gateway_image_tag}"
      ports {
        container_port = 8080
      }
      resources {
        cpu_idle = true
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
      }
      startup_probe {
        http_get {
          path = "/healthz"
        }
      }
      dynamic "env" {
        for_each = {
          AGENT_CLOUD              = "gcp"
          AGENT_ENV                = var.env
          GOOGLE_CLOUD_PROJECT     = var.project_id
          AGENT_BUCKET             = module.base.bucket_name
          ENTRA_TENANT_ID          = var.entra_tenant_id
          ENTRA_AUDIENCE           = var.snowflake_app_id_uri
          SNOWFLAKE_SCOPE          = var.snowflake_scope
          SNOWFLAKE_ACCOUNT_URL    = local.snowflake_account_url
          ALLOWED_ORIGINS          = var.allowed_origins
          TEAMS_WEBHOOKS_SECRET_ID = google_secret_manager_secret.teams_webhooks.id
        }
        content {
          name  = env.key
          value = env.value
        }
      }
    }
  }
  depends_on = [google_project_service.run, google_kms_crypto_key_iam_member.run]
}

# El agente de servicio de Cloud Run cifra la revisión con la CMEK del caso
data "google_project" "this" {}

resource "google_kms_crypto_key_iam_member" "run" {
  crypto_key_id = module.base.kms_key_id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:service-${data.google_project.this.number}@serverless-robot-prod.iam.gserviceaccount.com"
}

resource "google_cloud_run_v2_service_iam_member" "public" {
  name     = google_cloud_run_v2_service.gateway.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers" # Teams y la web no presentan credenciales de Google; /api/* exige JWT de Entra ID (aplicación y Snowflake)
}

variable "gateway_image_tag" {
  type    = string
  default = "v1"
}

variable "gateway_max_instances" {
  description = "Instancias máximas del gateway (limita costo y abuso)"
  type        = number
  default     = 5
}

output "gateway_url" { value = google_cloud_run_v2_service.gateway.uri }
output "gateway_service_account" { value = google_service_account.gateway.email }
