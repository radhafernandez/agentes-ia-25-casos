# OCR de estados financieros escaneados (Textract) y extracción programada de filings.

data "aws_iam_policy_document" "textract" {
  statement {
    sid       = "TextractAsync"
    actions   = ["textract:StartDocumentTextDetection", "textract:GetDocumentTextDetection"]
    resources = ["*"] # Textract no admite permisos a nivel de recurso para estas acciones
  }
}

resource "aws_iam_role_policy" "textract" {
  name   = "textract-ocr"
  role   = element(split("/", module.base.runtime_role_arn), length(split("/", module.base.runtime_role_arn)) - 1)
  policy = data.aws_iam_policy_document.textract.json
}

# Lote diario: procesa el último 10-K/10-Q de cada emisor de coverage/universe.csv que aún no tenga salida.
module "batch" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "filings"
  env                 = var.env
  job                 = "batch"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "batch_extract" }
  schedule_expression = var.batch_schedule
  timezone            = "America/New_York"
  enabled             = var.batch_enabled
}

variable "sec_user_agent" {
  description = "Empresa y correo de contacto exigidos por la SEC, ej. 'Mi Empresa datos@miempresa.com'"
  type        = string
}

variable "edgar_source" {
  description = "sec (internet) o store (espejo en el bucket bajo edgar/)"
  type        = string
  default     = "sec"
}

variable "batch_schedule" {
  description = "Días hábiles a las 7:00 p. m. hora de Nueva York (después del cierre de EDGAR a las 5:30 p. m.)"
  type        = string
  default     = "cron(0 19 ? * MON-FRI *)"
}

variable "batch_enabled" {
  type    = bool
  default = true
}
