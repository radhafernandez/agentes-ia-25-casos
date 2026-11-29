# Reporte diario de atención automatizada (06:00 UTC, con los datos del día anterior). Antes: make package-scheduler-aws

module "daily_report" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "support"
  env                 = var.env
  job                 = "report"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "report", yesterday = true }
  schedule_expression = "cron(0 6 * * ? *)"
  timezone            = "UTC"
}
