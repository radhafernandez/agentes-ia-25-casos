# OCR de informes de laboratorio escaneados: Document Intelligence de la cuenta AIServices de Foundry.
# Registre el agente con --extra-env AGENT_OCR=docintel --extra-env DOCINTEL_ENDPOINT=<salida docintel_endpoint>.

resource "azurerm_role_assignment" "agent_docintel" {
  scope                = module.base.foundry_account_id
  role_definition_name = "Cognitive Services User"
  principal_id         = module.base.agent_identity_principal_id
}

output "docintel_endpoint" { value = data.azurerm_cognitive_account.foundry.endpoint }
