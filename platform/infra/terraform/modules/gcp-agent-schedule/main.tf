# Ejecución programada: Cloud Scheduler -> Agent Engine (:streamQuery) con token OAuth de la cuenta del agente.

terraform {
  required_version = ">= 1.7"
  required_providers {
    google = { source = "hashicorp/google", version = ">= 7.0, < 9.0" }
  }
}

resource "google_project_service" "scheduler" {
  service            = "cloudscheduler.googleapis.com"
  disable_on_destroy = false
}

resource "google_cloud_scheduler_job" "this" {
  name      = "${var.name}-${var.env}-${var.job}"
  region    = var.region
  schedule  = var.schedule
  time_zone = var.time_zone
  paused    = !var.enabled

  attempt_deadline = "1800s"
  retry_config { retry_count = 2 }

  http_target {
    http_method = "POST"
    uri         = "https://${var.region}-aiplatform.googleapis.com/v1/${var.reasoning_engine_id}:streamQuery"
    headers     = { "Content-Type" = "application/json" }
    body = base64encode(jsonencode({
      class_method = "stream_query"
      input        = { user_id = "scheduler", message = var.message }
    }))
    oauth_token {
      service_account_email = var.service_account
      scope                 = "https://www.googleapis.com/auth/cloud-platform"
    }
  }

  depends_on = [google_project_service.scheduler]
}
