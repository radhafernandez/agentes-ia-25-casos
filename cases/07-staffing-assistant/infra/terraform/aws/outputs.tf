output "agent_runtime_arn" { value = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn }
output "bucket_name" { value = module.base.bucket_name }
output "ecr_repository_url" { value = module.base.ecr_repository_url }
output "guardrail_id" { value = module.base.guardrail_id }
output "guardrail_version" { value = module.base.guardrail_version }
output "log_group" { value = module.base.log_group_name }
output "weekly_plan_function" { value = module.weekly_plan.function_name }
