# Revisión diaria y digest semanal con Cloud Scheduler -> Agent Engine.

module "scan" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "compet"
  env                 = var.env
  job                 = "scan"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta scan_competitors y devuelve el resultado sin comentarios."
  schedule            = "0 6 * * *"
  time_zone           = var.timezone
}

module "digest" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "compet"
  env                 = var.env
  job                 = "digest"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta weekly_digest con days=7 y devuelve el resultado sin comentarios."
  schedule            = "30 7 * * 1"
  time_zone           = var.timezone
}

variable "timezone" {
  type    = string
  default = "America/Santo_Domingo"
}

variable "crawler_user_agent" {
  description = "Nombre del bot y correo de contacto para las páginas vigiladas, ej. 'MiBancoCI/1.0 (ci@mibanco.com)'"
  type        = string
}

variable "sec_user_agent" {
  description = "Empresa y correo de contacto exigidos por la SEC (benchmark XBRL)"
  type        = string
}

variable "web_source" {
  description = "http (sitios reales) o store (páginas de ejemplo en web/fixtures)"
  type        = string
  default     = "http"
}

variable "edgar_source" {
  type    = string
  default = "sec"
}
