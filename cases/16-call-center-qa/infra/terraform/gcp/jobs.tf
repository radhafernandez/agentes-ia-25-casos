# Proceso nocturno (02:00 UTC) y reporte semanal (lunes 11:00 UTC) con Cloud Scheduler -> Agent Engine.
# El mensaje pide la acción al agente; para lotes grandes use Cloud Run Jobs con `python -m agentkit.jobs qa_agent nightly`.

module "nightly" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "callqa"
  env                 = var.env
  job                 = "nightly"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta process_pending y lista las alertas críticas del día."
  schedule            = "0 2 * * *"
  time_zone           = "UTC"
}

module "weekly" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "callqa"
  env                 = var.env
  job                 = "weekly"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta weekly_report para la semana anterior y resume los agentes con fallas críticas."
  schedule            = "0 11 * * 1"
  time_zone           = "UTC"
}
