output "resource_group_name" { value = azurerm_resource_group.this.name }
output "foundry_account_id" { value = azurerm_cognitive_account.foundry.id }
output "foundry_project_endpoint" {
  description = "Valor de FOUNDRY_PROJECT_ENDPOINT"
  value       = "https://${azurerm_cognitive_account.foundry.custom_subdomain_name}.services.ai.azure.com/api/projects/${azurerm_cognitive_account_project.this.name}"
}
output "storage_account_url" { value = azurerm_storage_account.data.primary_blob_endpoint }
output "storage_container" { value = azurerm_storage_container.data.name }
output "storage_account_id" { value = azurerm_storage_account.data.id }
output "agent_identity_id" { value = azurerm_user_assigned_identity.agent.id }
output "agent_identity_client_id" { value = azurerm_user_assigned_identity.agent.client_id }
output "agent_identity_principal_id" { value = azurerm_user_assigned_identity.agent.principal_id }
output "key_vault_uri" { value = azurerm_key_vault.this.vault_uri }
output "app_insights_connection_string" {
  value     = azurerm_application_insights.this.connection_string
  sensitive = true
}
output "log_analytics_workspace_id" { value = azurerm_log_analytics_workspace.this.id }
output "key_vault_id" { value = azurerm_key_vault.this.id }

output "name_suffix" {
  description = "Sufijo de nombres globales; los casos lo agregan al nombre de su ACR"
  value       = local.suffix
}
