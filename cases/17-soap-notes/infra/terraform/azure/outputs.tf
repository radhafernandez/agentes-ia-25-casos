output "foundry_project_endpoint" { value = module.base.foundry_project_endpoint }
output "storage_account_url" { value = module.base.storage_account_url }
output "storage_container" { value = module.base.storage_container }
output "acr_login_server" { value = azurerm_container_registry.acr.login_server }
output "agent_identity_client_id" { value = module.base.agent_identity_client_id }
output "resource_group" { value = module.base.resource_group_name }
output "fhir_base_url" { value = local.fhir_base_url }
output "speech_endpoint" { value = azurerm_cognitive_account.speech.endpoint }
