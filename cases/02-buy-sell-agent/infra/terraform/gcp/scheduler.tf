# Escaneo periódico: Cloud Scheduler -> Agent Engine (:query) con token OAuth de la cuenta del agente.

resource "google_project_service" "scheduler" {
  service            = "cloudscheduler.googleapis.com"
  disable_on_destroy = false
}

resource "google_cloud_scheduler_job" "scan" {
  name      = "buy-sell-agent-${var.env}-scan"
  region    = var.region
  schedule  = var.scan_schedule
  time_zone = var.scan_timezone

  attempt_deadline = "1800s"
  retry_config { retry_count = 2 }

  http_target {
    http_method = "POST"
    uri         = "https://${var.region}-aiplatform.googleapis.com/v1/${google_vertex_ai_reasoning_engine.agent.id}:streamQuery"
    headers     = { "Content-Type" = "application/json" }
    body = base64encode(jsonencode({
      class_method = "stream_query"
      input        = { user_id = "scheduler", message = "Ejecuta scan_coverage: revisa nuevos resultados de la cobertura y analízalos." }
    }))
    oauth_token {
      service_account_email = module.base.agent_service_account
      scope                 = "https://www.googleapis.com/auth/cloud-platform"
    }
  }

  depends_on = [google_project_service.scheduler]
}

variable "scan_schedule" {
  type    = string
  default = "*/30 7-20 * * 1-5"
}

variable "scan_timezone" {
  type    = string
  default = "America/New_York"
}
