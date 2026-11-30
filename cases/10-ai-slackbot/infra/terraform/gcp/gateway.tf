# Gateway de Slack en Cloud Run. CPU siempre asignada (cpu_idle = false) para que los listeners diferidos
# terminen después de responder a Slack. La invocación es pública porque Slack no usa identidad de Google;
# la aplicación verifica la firma de cada solicitud.

resource "google_project_service" "gateway" {
  for_each           = toset(["run.googleapis.com", "secretmanager.googleapis.com"])
  service            = each.value
  disable_on_destroy = false
}

resource "google_secret_manager_secret" "slack" {
  for_each  = toset(["slack-bot-token", "slack-signing-secret"])
  secret_id = "ai-slackbot-${var.env}-${each.value}"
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
  for_each  = google_secret_manager_secret.slack
  secret_id = each.value.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${module.base.agent_service_account}"
}

resource "google_cloud_run_v2_service" "gateway" {
  name                = "ai-slackbot-${var.env}-gateway"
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
        cpu_idle = false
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
        name = "SLACK_BOT_TOKEN"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.slack["slack-bot-token"].secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "SLACK_SIGNING_SECRET"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.slack["slack-signing-secret"].secret_id
            version = "latest"
          }
        }
      }
    }
  }
  depends_on = [google_secret_manager_secret_iam_member.gateway]
}

resource "google_cloud_run_v2_service_iam_member" "slack_public" {
  name     = google_cloud_run_v2_service.gateway.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers"
}

variable "gateway_image_tag" {
  type    = string
  default = "v1"
}

output "slack_events_url" { value = "${google_cloud_run_v2_service.gateway.uri}/slack/events" }
