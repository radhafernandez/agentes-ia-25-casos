# Gateway del asistente en Cloud Run, con su propia cuenta de servicio (distinta de la del agente): es la única que
# descifra la bóveda de tokens. Cada solicitud /api/* trae un token de Microsoft Entra ID validado en la aplicación.
# La invocación es pública porque Teams y la web no presentan un token de Google; en producción, ponga un balanceador
# externo con Cloud Armor delante (límite de tasa y reglas preconfiguradas).

resource "google_project_service" "run" {
  service            = "run.googleapis.com"
  disable_on_destroy = false
}

resource "google_service_account" "gateway" {
  account_id   = substr("salesforce-asst-${var.env}-gw", 0, 30)
  display_name = "Gateway del asistente de Salesforce (${var.env})"
}

resource "google_project_iam_member" "gateway_models" {
  for_each = toset(["roles/aiplatform.user", "roles/serviceusage.serviceUsageConsumer"])
  project  = var.project_id
  role     = each.value
  member   = "serviceAccount:${google_service_account.gateway.email}"
}

# Carpeta administrada sf/: listar, leer y escribir propuestas, auditoría, tokens cifrados y estados de OAuth
resource "google_storage_managed_folder" "sales" {
  bucket        = module.base.bucket_name
  name          = "sf/"
  force_destroy = false
}

resource "google_storage_managed_folder_iam_member" "gateway" {
  bucket         = module.base.bucket_name
  managed_folder = google_storage_managed_folder.sales.name
  role           = "roles/storage.objectUser"
  member         = "serviceAccount:${google_service_account.gateway.email}"
}

resource "google_cloud_run_v2_service" "gateway" {
  name                = "salesforce-assistant-${var.env}-gateway"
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
          memory = "1Gi"
        }
      }
      startup_probe {
        http_get {
          path = "/healthz"
        }
      }
      dynamic "env" {
        for_each = merge({
          AGENT_CLOUD          = "gcp"
          AGENT_ENV            = var.env
          AGENT_MODEL_ID       = var.model_id
          AGENT_FAST_MODEL_ID  = var.fast_model_id
          GOOGLE_CLOUD_PROJECT = var.project_id
          AGENT_MODEL_LOCATION = var.model_location == "" ? var.region : var.model_location
          AGENT_BUCKET         = module.base.bucket_name
          ENTRA_TENANT_ID      = var.entra_tenant_id
          ENTRA_AUDIENCE       = var.entra_audience
          ALLOWED_ORIGINS      = var.allowed_origins
          SF_LOGIN_URL         = var.sf_login_url
          SF_CLIENT_ID         = var.sf_client_id
          SF_REDIRECT_URI      = var.sf_redirect_uri
          SF_CLIENT_SECRET_ID  = var.sf_app_requires_secret ? google_secret_manager_secret.sf_client[0].id : ""
          TOKEN_VAULT          = "gcp"
          TOKEN_KMS_KEY        = google_kms_crypto_key.tokens.id
        }, var.extra_env)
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
  member   = "allUsers" # Teams y la web no presentan credenciales de Google; /api/* exige JWT de Entra ID en la aplicación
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
