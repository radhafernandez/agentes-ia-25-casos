# Caso 24 en Google Cloud: datos de Salesforce, llave de Cloud KMS de la bóveda de tokens (solo la cuenta del gateway),
# secretos sin valor en el estado y tareas programadas (higiene semanal y reporte mensual) con el usuario de integración.
# Valores: gcloud secrets versions add salesforce-assistant-<env>-integration --data-file=<archivo>   (contenido: {"client_id":"...","client_secret":"..."})

variable "sf_login_url" {
  type = string
  validation {
    condition     = startswith(var.sf_login_url, "https://")
    error_message = "sf_login_url debe ser https."
  }
}

variable "sf_client_id" {
  type = string
}

variable "sf_redirect_uri" {
  description = "<gateway_url>/api/salesforce/callback (se completa tras el primer apply)"
  type        = string
  default     = ""
}

variable "sf_app_requires_secret" {
  type    = bool
  default = false
}

variable "entra_tenant_id" {
  type = string
}

variable "entra_audience" {
  type = string
}

variable "allowed_origins" {
  type    = string
  default = ""
}

variable "schedule_timezone" {
  type    = string
  default = "America/Santo_Domingo"
}

locals {
  sales_env = {
    SF_LOGIN_URL             = var.sf_login_url
    SF_INTEGRATION_SECRET_ID = google_secret_manager_secret.sf_integration.id
  }
}

# ---------- Bóveda de refresh tokens ----------
resource "google_kms_key_ring" "tokens" {
  name     = "salesforce-assistant-${var.env}-tokens"
  location = var.region
}

resource "google_kms_crypto_key" "tokens" {
  # checkov:skip=CKV_GCP_82:La eliminación de la llave se protege con prevent_destroy en prod y con la destrucción programada de 30 días de Cloud KMS
  name                       = "refresh-tokens"
  key_ring                   = google_kms_key_ring.tokens.id
  rotation_period            = "7776000s"
  destroy_scheduled_duration = "2592000s"
}

resource "google_kms_crypto_key_iam_member" "gateway_tokens" {
  crypto_key_id = google_kms_crypto_key.tokens.id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:${google_service_account.gateway.email}"
}

# ---------- Secretos (Secret Manager con CMEK del caso) ----------
resource "google_project_service" "secretmanager" {
  service            = "secretmanager.googleapis.com"
  disable_on_destroy = false
}

resource "google_project_service_identity" "secretmanager" {
  provider = google-beta
  service  = "secretmanager.googleapis.com"
}

resource "google_kms_crypto_key_iam_member" "secretmanager" {
  crypto_key_id = module.base.kms_key_id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:${google_project_service_identity.secretmanager.email}"
}

resource "google_secret_manager_secret" "sf_integration" {
  secret_id = "salesforce-assistant-${var.env}-integration"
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

resource "google_secret_manager_secret_iam_member" "agent_integration" {
  secret_id = google_secret_manager_secret.sf_integration.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${module.base.agent_service_account}"
}

resource "google_secret_manager_secret" "sf_client" {
  count     = var.sf_app_requires_secret ? 1 : 0
  secret_id = "salesforce-assistant-${var.env}-user-app"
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

resource "google_secret_manager_secret_iam_member" "gateway_client" {
  count     = var.sf_app_requires_secret ? 1 : 0
  secret_id = google_secret_manager_secret.sf_client[0].id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.gateway.email}"
}

# ---------- Tareas programadas (mensajes al agente: weekly_hygiene y monthly_report) ----------
module "hygiene" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "sales"
  env                 = var.env
  job                 = "hygiene"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta weekly_hygiene y devuelve el resultado sin comentarios."
  schedule            = "0 6 * * 1"
  time_zone           = var.schedule_timezone
}

module "report" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "sales"
  env                 = var.env
  job                 = "report"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta monthly_report con month=anterior y devuelve el resultado sin comentarios."
  schedule            = "0 7 1 * *"
  time_zone           = var.schedule_timezone
}

output "token_kms_key" { value = google_kms_crypto_key.tokens.id }
output "sf_integration_secret" { value = google_secret_manager_secret.sf_integration.id }
