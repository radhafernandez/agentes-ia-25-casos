output "pool" { value = google_iam_workforce_pool.entra.name }
output "entra_client_id" { value = azuread_application.gcp.client_id }

output "principal_set_group_prefix" {
  description = "Prefijo para invoker_members de cada caso: agregue el id de objeto del grupo de Entra ID"
  value       = "principalSet://iam.googleapis.com/locations/global/workforcePools/${var.pool_id}/group/"
}

output "console_sign_in_url" {
  value = "https://auth.cloud.google/signin/locations/global/workforcePools/${var.pool_id}/providers/${var.provider_id}?continueUrl=https://console.cloud.google/"
}

output "gcloud_login_config" {
  value = "gcloud iam workforce-pools create-login-config locations/global/workforcePools/${var.pool_id}/providers/${var.provider_id} --output-file=login-config.json"
}
