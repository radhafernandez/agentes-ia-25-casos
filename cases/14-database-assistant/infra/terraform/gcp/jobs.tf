# Revisión semanal de rendimiento (lunes 05:00 UTC) con Cloud Scheduler -> Agent Engine.

module "performance_review" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "database"
  env                 = var.env
  job                 = "perf"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta la revisión de rendimiento de la base (review_performance) y resume los índices sugeridos para el DBA."
  schedule            = "0 5 * * 1"
  time_zone           = "UTC"
}
