# OCR de estados financieros escaneados (Document AI con CMEK) y extracción programada de filings.

module "ocr" {
  source     = "../../../../../platform/infra/terraform/modules/gcp-docai-ocr"
  name       = "filings"
  env        = var.env
  location   = var.docai_location
  depends_on = [module.base]
}

module "batch" {
  source              = "../../../../../platform/infra/terraform/modules/gcp-agent-schedule"
  name                = "filings"
  env                 = var.env
  job                 = "batch"
  region              = var.region
  reasoning_engine_id = google_vertex_ai_reasoning_engine.agent.id
  service_account     = module.base.agent_service_account
  message             = "Ejecuta la acción batch_extract: procesa los filings nuevos del universo de cobertura."
  schedule            = var.batch_schedule
  time_zone           = "America/New_York"
  enabled             = var.batch_enabled
}

variable "docai_location" {
  type    = string
  default = "us"
}

variable "sec_user_agent" {
  description = "Empresa y correo de contacto exigidos por la SEC"
  type        = string
}

variable "edgar_source" {
  type    = string
  default = "sec"
}

variable "batch_schedule" {
  type    = string
  default = "0 19 * * 1-5"
}

variable "batch_enabled" {
  type    = bool
  default = true
}
