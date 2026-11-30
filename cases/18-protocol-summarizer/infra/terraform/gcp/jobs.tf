# Diario (10:00 UTC): procesa versiones nuevas de protocolos.

module "check_versions" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "protocol"
  env                 = var.env
  job                 = "versions"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta check_new_versions y resume los cambios de las enmiendas procesadas."
  schedule            = "0 10 * * *"
  time_zone           = "UTC"
}
