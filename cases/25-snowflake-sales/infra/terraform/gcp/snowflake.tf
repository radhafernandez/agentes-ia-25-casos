# Caso 25 en Google Cloud: conexión con Snowflake, secreto de los flujos de Teams (solo la cuenta del gateway lo lee) y
# tareas programadas (resumen semanal y uso mensual). El agente entra a Snowflake como SVC_ASISTENTE_VENTAS con su
# cuenta de servicio (federación de identidades, sin secretos). Después del apply:
#   python scripts/deploy_snowflake.py ... --wif gcp --wif-valor $(terraform output -raw agent_service_account_unique_id)
# Valor del secreto: gcloud secrets versions add snowflake-sales-<env>-teams-webhooks --data-file=<archivo>   (contenido: {"ventas-metro":"https://..."})

variable "snowflake_account" {
  description = "Identificador de la cuenta de Snowflake (<org>-<cuenta>)"
  type        = string
  validation {
    condition     = can(regex("^[A-Za-z0-9_-]+$", var.snowflake_account))
    error_message = "snowflake_account debe ser <org>-<cuenta>."
  }
}

variable "snowflake_warehouse" {
  type    = string
  default = "WH_ASISTENTE_VENTAS"
}

variable "entra_tenant_id" {
  type = string
}

variable "snowflake_app_id_uri" {
  description = "Application ID URI del recurso de Snowflake en Entra ID (api://...)"
  type        = string
}

variable "snowflake_scope" {
  type    = string
  default = "session:role-any"
}

variable "allowed_origins" {
  type    = string
  default = ""
}

variable "schedule_timezone" {
  type    = string
  default = "America/Santo_Domingo"
}

data "google_service_account" "agent" {
  account_id = module.base.agent_service_account
}

locals {
  snowflake_account_url = "https://${lower(var.snowflake_account)}.snowflakecomputing.com"
  snow_env = {
    SNOWFLAKE_ACCOUNT      = var.snowflake_account
    SNOWFLAKE_WIF_PROVIDER = "GCP"
    SNOWFLAKE_USER         = "SVC_ASISTENTE_VENTAS"
    SNOWFLAKE_WAREHOUSE    = var.snowflake_warehouse
    SNOWFLAKE_ROLE         = "VENTAS_SERVICIO"
  }
}

# ---------- Secreto de los flujos de Teams (Secret Manager con CMEK del caso) ----------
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

resource "google_secret_manager_secret" "teams_webhooks" {
  secret_id = "snowflake-sales-${var.env}-teams-webhooks"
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

resource "google_secret_manager_secret_iam_member" "gateway_teams" {
  secret_id = google_secret_manager_secret.teams_webhooks.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.gateway.email}"
}

# ---------- Tareas programadas (mensajes al agente) ----------
module "weekly" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "snow"
  env                 = var.env
  job                 = "weekly"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta weekly_run sin argumentos y devuelve el resultado sin comentarios."
  schedule            = "0 6 * * 1"
  time_zone           = var.schedule_timezone
}

module "usage" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "snow"
  env                 = var.env
  job                 = "usage"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta usage_report con month=anterior y devuelve el resultado sin comentarios."
  schedule            = "0 7 1 * *"
  time_zone           = var.schedule_timezone
}

output "agent_service_account_unique_id" {
  description = "Para el usuario de servicio de Snowflake (WIF): --wif gcp --wif-valor <este valor>"
  value       = data.google_service_account.agent.unique_id
}
output "teams_webhooks_secret" { value = google_secret_manager_secret.teams_webhooks.id }
