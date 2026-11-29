output "reasoning_engine" { value = google_vertex_ai_reasoning_engine.agent.id }
output "bucket_name" { value = module.base.bucket_name }
output "agent_service_account" { value = module.base.agent_service_account }
output "artifact_registry" { value = module.base.artifact_registry }
output "fhir_base_url" { value = local.fhir_base_url }
