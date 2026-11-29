# Planificación semanal automática con Cloud Scheduler -> Agent Engine.

module "weekly_plan" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "staffing"
  env                 = var.env
  job                 = "plan"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta plan_week con week_start = next para generar el horario de la próxima semana."
  schedule            = "0 14 * * 4"
  time_zone           = "America/Santo_Domingo"
}
