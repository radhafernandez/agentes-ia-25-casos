# Reporte diario de atención automatizada con Cloud Scheduler -> Agent Engine.

module "daily_report" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "support"
  env                 = var.env
  job                 = "report"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta daily_report con yesterday=true y devuelve el resultado sin comentarios."
  schedule            = "0 6 * * *"
  time_zone           = "UTC"
}
