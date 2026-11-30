# Proceso nocturno (02:00 UTC): transcripciones pendientes, normalización y evaluación.
# Reporte semanal (lunes 11:00 UTC = 7:00 a. m. en Santo Domingo): coaching de la semana anterior para revisión del supervisor.
# Antes: make package-scheduler-aws

module "nightly" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "callqa"
  env                 = var.env
  job                 = "nightly"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "nightly" }
  schedule_expression = "cron(0 2 * * ? *)"
  timezone            = "UTC"
}

module "weekly" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "callqa"
  env                 = var.env
  job                 = "weekly"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "weekly_report" }
  schedule_expression = "cron(0 11 ? * MON *)"
  timezone            = "UTC"
}
