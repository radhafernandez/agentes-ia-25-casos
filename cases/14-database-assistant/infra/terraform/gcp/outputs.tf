output "reasoning_engine" { value = google_vertex_ai_reasoning_engine.agent.id }
output "bucket_name" { value = module.base.bucket_name }
output "agent_service_account" { value = module.base.agent_service_account }
output "artifact_registry" { value = module.base.artifact_registry }
output "db_instance_connection_name" { value = local.db_instance }
output "db_agent_user" { value = local.db_user }
output "db_admin_secret" { value = var.create_database ? google_secret_manager_secret.admin[0].secret_id : null }
