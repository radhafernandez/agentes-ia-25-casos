# Resúmenes previos a consulta cada noche (23:00 UTC = 7:00 p. m. en Santo Domingo) para la agenda del día siguiente.
# Antes: make package-scheduler-aws

module "previsit_batch" {
  source              = "../../../../../platform/infra/terraform/modules/aws-agent-schedule"
  name                = "reports"
  env                 = var.env
  job                 = "previsit"
  agent_runtime_arn   = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  kms_key_arn         = module.base.kms_key_arn
  package_dir         = "${path.module}/../../../build/scheduler"
  payload             = { action = "previsit_batch", practitioner_ids = var.previsit_practitioners }
  schedule_expression = "cron(0 23 * * ? *)"
  timezone            = "UTC"
}
