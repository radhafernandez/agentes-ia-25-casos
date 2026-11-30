# Diario (10:00 UTC = 6:00 a. m. en Santo Domingo): procesa versiones nuevas de protocolos y notifica las enmiendas.
# Antes: make package-scheduler-aws

module "check_versions" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "protocol"
  env                 = var.env
  job                 = "versions"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "check_new_versions" }
  schedule_expression = "cron(0 10 * * ? *)"
  timezone            = "UTC"
}
