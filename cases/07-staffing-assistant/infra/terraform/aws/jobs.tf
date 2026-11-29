# Planificación semanal automática: cada jueves genera el horario de la semana siguiente (queda pendiente de aprobación).
# Antes de aplicar: make package-scheduler-aws

module "weekly_plan" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "staffing"
  env                 = var.env
  job                 = "plan"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "plan_week", week_start = "next" }
  schedule_expression = var.plan_schedule
  timezone            = var.timezone
}

variable "plan_schedule" {
  type    = string
  default = "cron(0 14 ? * THU *)"
}

variable "timezone" {
  type    = string
  default = "America/Santo_Domingo"
}
