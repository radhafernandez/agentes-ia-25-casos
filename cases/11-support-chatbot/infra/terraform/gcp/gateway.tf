# Gateway web del chatbot en Cloud Run. Invocación pública (clientes del sitio); la identidad del cliente llega
# como JWT y la verifica la aplicación. En producción, use un balanceador externo con Cloud Armor delante.

resource "google_project_service" "gateway" {
  for_each           = toset(["run.googleapis.com", "secretmanager.googleapis.com"])
  service            = each.value
  disable_on_destroy = false
}

resource "google_secret_manager_secret" "app" {
  for_each  = toset(["jwt-secret", "backend-api-key"])
  secret_id = "support-chatbot-${var.env}-${each.value}"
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
  depends_on = [google_project_service.gateway, google_kms_crypto_key_iam_member.secretmanager]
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

resource "google_secret_manager_secret_iam_member" "gateway" {
  for_each  = google_secret_manager_secret.app
  secret_id = each.value.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${module.base.agent_service_account}"
}

resource "google_cloud_run_v2_service" "gateway" {
  name                = "support-chatbot-${var.env}-gateway"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = var.env == "prod"

  template {
    service_account = module.base.agent_service_account
    scaling {
      min_instance_count = 1
      max_instance_count = 10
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
      env {
        name  = "AGENT_CLOUD"
        value = "gcp"
      }
      env {
        name  = "AGENT_ENV"
        value = var.env
      }
      env {
        name  = "AGENT_MODEL_ID"
        value = var.model_id
      }
      env {
        name  = "AGENT_FAST_MODEL_ID"
        value = var.fast_model_id
      }
      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }
      env {
        name  = "AGENT_MODEL_LOCATION"
        value = var.model_location == "" ? var.region : var.model_location
      }
      env {
        name  = "AGENT_BUCKET"
        value = module.base.bucket_name
      }
      env {
        name  = "ALLOWED_ORIGINS"
        value = var.allowed_origins
      }
      env {
        name  = "BACKEND_URL"
        value = var.backend_url
      }
      env {
        name  = "JWT_JWKS_URL"
        value = var.jwt_jwks_url
      }
      env {
        name  = "JWT_ISSUER"
        value = var.jwt_issuer
      }
      env {
        name  = "JWT_AUDIENCE"
        value = var.jwt_audience
      }
      env {
        name  = "HANDOFF_WEBHOOK"
        value = var.handoff_webhook
      }
      env {
        name = "JWT_SECRET"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.app["jwt-secret"].secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "BACKEND_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.app["backend-api-key"].secret_id
            version = "latest"
          }
        }
      }
    }
  }
  depends_on = [google_secret_manager_secret_iam_member.gateway]
}

resource "google_cloud_run_v2_service_iam_member" "public" {
  name     = google_cloud_run_v2_service.gateway.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers"
}

variable "gateway_image_tag" {
  type    = string
  default = "v1"
}

output "chat_url" { value = google_cloud_run_v2_service.gateway.uri }

variable "allowed_origins" {
  description = "Orígenes permitidos para CORS (sitio web de la empresa), separados por coma"
  type        = string
  default     = ""
}

variable "backend_url" {
  description = "API de pedidos y casos (vacío: datos de demostración en el almacenamiento)"
  type        = string
  default     = ""
}

variable "jwt_jwks_url" {
  description = "JWKS del proveedor de identidad para validar JWT RS256 (vacío: HS256 con jwt-secret)"
  type        = string
  default     = ""
}

variable "jwt_issuer" {
  description = "Emisor (iss) esperado en los JWT del IdP cuando se usa jwt_jwks_url (vacío: no se valida; configúrelo en producción)"
  type        = string
  default     = ""
}

variable "jwt_audience" {
  description = "Audiencia (aud) esperada en los JWT (vacío: no se valida; configúrela en producción)"
  type        = string
  default     = ""
}

variable "handoff_webhook" {
  description = "Webhook del centro de contacto para traspasos (Amazon Connect, CCAI, Dynamics 365 Contact Center, Zendesk)"
  type        = string
  default     = ""
}
