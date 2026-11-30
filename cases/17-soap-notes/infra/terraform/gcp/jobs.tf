# Cada 15 minutos: borradores de consultas transcritas. Diario (07:00 UTC): purga de audio vencido.

module "process" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "soap"
  env                 = var.env
  job                 = "process"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta process_pending para generar los borradores de las consultas ya transcritas."
  schedule            = "*/15 * * * *"
  time_zone           = "UTC"
}

module "purge_audio" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "soap"
  env                 = var.env
  job                 = "purge"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta purge_audio para borrar el audio vencido según la política de retención."
  schedule            = "0 7 * * *"
  time_zone           = "UTC"
}
