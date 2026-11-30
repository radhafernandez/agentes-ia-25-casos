# Gateway del complemento de Word en Cloud Run. Sin secretos: cada solicitud /api/* trae un token de Microsoft Entra ID
# (Office SSO) que la aplicación valida con el JWKS público del inquilino; el equipo sale de los roles "Equipo.<equipo>".
# La invocación es pública porque Word no puede presentar un token de Google; en producción, ponga un balanceador
# externo con Cloud Armor delante (límite de tasa y reglas preconfiguradas).

resource "google_project_service" "run" {
  service            = "run.googleapis.com"
  disable_on_destroy = false
}

resource "google_cloud_run_v2_service" "gateway" {
  name                = "contract-redlining-${var.env}-gateway"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = var.env == "prod"

  template {
    service_account                  = module.base.agent_service_account
    encryption_key                   = module.base.kms_key_id
    timeout                          = "300s"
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
          AGENT_CLOUD            = "gcp"
          AGENT_ENV              = var.env
          AGENT_MODEL_ID         = var.model_id
          AGENT_FAST_MODEL_ID    = var.fast_model_id
          GOOGLE_CLOUD_PROJECT   = var.project_id
          AGENT_MODEL_LOCATION   = var.model_location == "" ? var.region : var.model_location
          AGENT_BUCKET           = module.base.bucket_name
          ENTRA_TENANT_ID        = var.entra_tenant_id
          ENTRA_AUDIENCE         = var.entra_audience
          ALLOWED_ORIGINS        = var.allowed_origins
          GATEWAY_MAX_BYTES      = "10485760"
          REDLINE_AUTHOR         = var.redline_author
          ESCALATION_WEBHOOK_URL = var.escalation_webhook_url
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
  member   = "allUsers" # Word no presenta credenciales de Google; /api/* exige JWT de Entra ID en la aplicación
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
