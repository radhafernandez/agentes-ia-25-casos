output "reasoning_engine" { value = google_vertex_ai_reasoning_engine.agent.id }
output "bucket_name" { value = module.base.bucket_name }
output "agent_service_account" { value = module.base.agent_service_account }
output "artifact_registry" { value = module.base.artifact_registry }
output "docai_processor_id" { value = module.ocr.processor_id }
output "batch_job" { value = module.batch.job_name }
