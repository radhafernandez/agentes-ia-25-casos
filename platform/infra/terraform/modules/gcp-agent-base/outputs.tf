output "bucket_name" { value = google_storage_bucket.data.name }
output "kms_key_id" { value = google_kms_crypto_key.this.id }
output "artifact_registry" { value = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.agent.repository_id}" }
output "agent_service_account" { value = google_service_account.agent.email }
output "model_armor_template" { value = var.enable_model_armor ? google_model_armor_template.this[0].id : null }
