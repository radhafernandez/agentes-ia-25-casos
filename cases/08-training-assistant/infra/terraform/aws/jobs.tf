# Reporte semanal de avance del curso (lunes 7:00 a. m.). Antes de aplicar: make package-scheduler-aws

module "weekly_report" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "training"
  env                 = var.env
  job                 = "report"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "report", course_id = var.report_course_id }
  schedule_expression = "cron(0 7 ? * MON *)"
  timezone            = "America/Santo_Domingo"
}

variable "report_course_id" {
  description = "Curso del reporte semanal (ej. reclamos-tarjetas)"
  type        = string
  default     = "reclamos-tarjetas"
}
