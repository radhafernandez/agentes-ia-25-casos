# Reporte semanal de avance con Cloud Scheduler -> Agent Engine.

module "weekly_report" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "training"
  env                 = var.env
  job                 = "report"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta progress_report con course_id=${var.report_course_id} y devuelve el resultado sin comentarios."
  schedule            = "0 7 * * 1"
  time_zone           = "America/Santo_Domingo"
}

variable "report_course_id" {
  type    = string
  default = "reclamos-tarjetas"
}
