# Revisión semanal de rendimiento (lunes 05:00 UTC): consultas costosas, FK sin índice y migración para aprobación del DBA.
# Antes: make package-scheduler-aws

module "performance_review" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "database"
  env                 = var.env
  job                 = "perf"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "performance_review", top = 20 }
  schedule_expression = "cron(0 5 ? * MON *)"
  timezone            = "UTC"
}
