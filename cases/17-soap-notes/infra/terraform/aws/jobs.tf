# Cada 15 minutos: normaliza transcripciones terminadas y genera borradores. Diario (07:00 UTC): purga de audio vencido.
# Antes: make package-scheduler-aws

module "process" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "soap"
  env                 = var.env
  job                 = "process"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "process" }
  schedule_expression = "rate(15 minutes)"
  timezone            = "UTC"
}

module "purge_audio" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "soap"
  env                 = var.env
  job                 = "purge"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "purge_audio" }
  schedule_expression = "cron(0 7 * * ? *)"
  timezone            = "UTC"
}
