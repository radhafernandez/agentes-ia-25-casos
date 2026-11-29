# Triage cada hora y priorización de vulnerabilidades diaria (con actualización de KEV y EPSS).
# Antes de aplicar: make package-scheduler-aws

module "triage" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "infosec"
  env                 = var.env
  job                 = "triage"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "triage", hours = 48 }
  schedule_expression = "rate(1 hour)"
  timezone            = "UTC"
}

module "vulns" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "infosec"
  env                 = var.env
  job                 = "vulns"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "vulns", refresh = true }
  schedule_expression = "cron(0 6 * * ? *)"
  timezone            = "America/Santo_Domingo"
}
