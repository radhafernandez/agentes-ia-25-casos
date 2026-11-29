# Resúmenes previos a consulta cada noche (23:00 UTC) con Cloud Scheduler -> Agent Engine.

module "previsit_batch" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "reports"
  env                 = var.env
  job                 = "previsit"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta previsit_batch para la agenda de mañana de los profesionales ${join(", ", var.previsit_practitioners)} y resume los hallazgos críticos."
  schedule            = "0 23 * * *"
  time_zone           = "UTC"
}
