# Azure AI Speech (batch transcription) solo con Microsoft Entra (sin llaves). El agente envía los trabajos con su
# identidad y firma URL SAS de delegación de usuario para las grabaciones y la carpeta de salida (Storage Blob Delegator).

resource "azurerm_cognitive_account" "speech" {
  # checkov:skip=CKV2_AZURE_22: cifrado con llave administrada por Microsoft; agregue customer_managed_key con Key Vault si su política lo exige
  name                          = "spch-${local.name}-${var.env}"
  resource_group_name           = module.base.resource_group_name
  location                      = var.location
  kind                          = "SpeechServices"
  sku_name                      = "S0"
  custom_subdomain_name         = "spch-${local.name}-${var.env}-${substr(md5(var.subscription_id), 0, 6)}"
  local_auth_enabled            = false
  public_network_access_enabled = true

  network_acls {
    default_action = "Allow" # hosted agent y job sin IP fija; autenticación solo con Entra
  }

  identity {
    type = "SystemAssigned"
  }
}

locals {
  name = "call-center-qa"
}

resource "azurerm_role_assignment" "agent_speech" {
  scope                = azurerm_cognitive_account.speech.id
  role_definition_name = "Cognitive Services Speech User"
  principal_id         = module.base.agent_identity_principal_id
}

data "azurerm_storage_account" "case" {
  name                = regex("https://([^.]+)\\.", module.base.storage_account_url)[0]
  resource_group_name = module.base.resource_group_name
}

resource "azurerm_role_assignment" "agent_delegator" {
  scope                = data.azurerm_storage_account.case.id
  role_definition_name = "Storage Blob Delegator"
  principal_id         = module.base.agent_identity_principal_id
}
