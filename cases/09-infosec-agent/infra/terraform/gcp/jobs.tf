# Triage cada hora y vulnerabilidades diarias con Cloud Scheduler -> Agent Engine.

module "triage" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "infosec"
  env                 = var.env
  job                 = "triage"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta la acción triage de las últimas 48 horas."
  schedule            = "0 * * * *"
  time_zone           = "UTC"
}

module "vulns" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "infosec"
  env                 = var.env
  job                 = "vulns"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta la acción vulns con refresh = true."
  schedule            = "0 6 * * *"
  time_zone           = "America/Santo_Domingo"
}
