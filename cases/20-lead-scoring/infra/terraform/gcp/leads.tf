# Caso 20 en Google Cloud: secretos de integración (sin valores en el estado), variables del agente y tareas.
# Cargue los valores con: printf '<valor>' | gcloud secrets versions add <secreto> --data-file=-
# Tareas con Cloud Scheduler -> Agent Engine: leads nuevos cada 15 minutos, reentrenamiento mensual (candidato) y
# monitoreo diario. Cada mensaje pide una herramienta concreta del agente.

variable "crm_provider" {
  description = "CRM de origen: local (ejemplo), hubspot, salesforce o dynamics"
  type        = string
  default     = "local"
  validation {
    condition     = contains(["local", "hubspot", "salesforce", "dynamics"], var.crm_provider)
    error_message = "crm_provider: local, hubspot, salesforce o dynamics."
  }
}

variable "dynamics_url" {
  type    = string
  default = ""
}

variable "enrichment_provider" {
  type    = string
  default = "local"
  validation {
    condition     = contains(["local", "http"], var.enrichment_provider)
    error_message = "enrichment_provider: local o http."
  }
}

variable "enrichment_url" {
  type    = string
  default = ""
}

variable "alert_webhook_url" {
  type    = string
  default = ""
}

locals {
  crm_secret_name = { hubspot = "HUBSPOT_TOKEN", salesforce = "SALESFORCE_CREDENTIALS", dynamics = "DYNAMICS_CREDENTIALS" }
  secrets = merge(
    var.crm_provider == "local" ? {} : { crm = local.crm_secret_name[var.crm_provider] },
    var.enrichment_provider == "http" ? { enrichment = "ENRICHMENT_API_KEY" } : {},
  )
  lead_env = merge(
    {
      CRM_PROVIDER        = var.crm_provider
      DYNAMICS_URL        = var.dynamics_url
      ENRICHMENT_PROVIDER = var.enrichment_provider
      ENRICHMENT_URL      = var.enrichment_url
      ALERT_WEBHOOK_URL   = var.alert_webhook_url
    },
    { for k, name in local.secrets : "${name}_SECRET_ID" => google_secret_manager_secret.integration[k].id },
  )
}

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

resource "google_secret_manager_secret" "integration" {
  for_each  = local.secrets
  secret_id = "lead-scoring-${var.env}-${each.key}"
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

resource "google_secret_manager_secret_iam_member" "agent" {
  for_each  = google_secret_manager_secret.integration
  secret_id = each.value.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${module.base.agent_service_account}"
}

module "score_pending" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "leads"
  env                 = var.env
  job                 = "score"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta process_pending_leads y devuelve el resultado sin comentarios."
  schedule            = "*/15 * * * *"
  time_zone           = "UTC"
}

module "train" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "leads"
  env                 = var.env
  job                 = "train"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta train_model y devuelve la versión del candidato y su compuerta. No publiques el modelo."
  schedule            = "0 3 1 * *"
  time_zone           = "UTC"
}

module "monitor" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "leads"
  env                 = var.env
  job                 = "monitor"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta run_monitoring y devuelve las alertas."
  schedule            = "0 11 * * *"
  time_zone           = "UTC"
}

output "integration_secrets" { value = { for k, s in google_secret_manager_secret.integration : k => s.secret_id } }

# Dueño del modelo: publica candidatos con scripts/promote_model.py usando su identidad federada (el agente no puede).
variable "model_owner_members" {
  description = "Principales que publican modelos (ej. principalSet://.../group/<id-grupo-entra>)"
  type        = list(string)
  default     = []
}

# Carpetas administradas: el rol permite listar, leer y escribir dentro (una condición por prefijo no autoriza listar)
resource "google_storage_managed_folder" "model_owner" {
  for_each      = length(var.model_owner_members) > 0 ? toset(["leads/models/", "leads/audit/"]) : toset([])
  bucket        = module.base.bucket_name
  name          = each.value
  force_destroy = false
}

resource "google_storage_managed_folder_iam_member" "model_owner" {
  for_each       = { for pair in setproduct(["leads/models/", "leads/audit/"], var.model_owner_members) : "${pair[0]} ${pair[1]}" => pair }
  bucket         = module.base.bucket_name
  managed_folder = google_storage_managed_folder.model_owner[each.value[0]].name
  role           = "roles/storage.objectUser"
  member         = each.value[1]
}
