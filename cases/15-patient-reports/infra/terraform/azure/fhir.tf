# Azure Health Data Services: workspace + FHIR service R4 con autenticación Microsoft Entra. La identidad del agente tiene
# FHIR Data Contributor solo en este servicio. Registros de auditoría (AuditLogs) a Log Analytics. Requiere el anexo de
# HIPAA/BAA de Microsoft para PHI.

data "azurerm_client_config" "current" {}

locals {
  hds_workspace = "hds${substr(replace("patientreports${var.env}", "-", ""), 0, 20)}"
  fhir_name     = "fhir${var.env}"
  fhir_base_url = "https://${local.hds_workspace}-${local.fhir_name}.fhir.azurehealthcareapis.com"
}

resource "azurerm_healthcare_workspace" "this" {
  name                = local.hds_workspace
  resource_group_name = module.base.resource_group_name
  location            = var.location
}

resource "azurerm_healthcare_fhir_service" "this" {
  name                = local.fhir_name
  resource_group_name = module.base.resource_group_name
  location            = var.location
  workspace_id        = azurerm_healthcare_workspace.this.id
  kind                = "fhir-R4"

  authentication {
    authority = "https://login.microsoftonline.com/${data.azurerm_client_config.current.tenant_id}"
    audience  = local.fhir_base_url
  }

  identity {
    type = "SystemAssigned"
  }
}

resource "azurerm_role_assignment" "agent_fhir" {
  scope                = azurerm_healthcare_fhir_service.this.id
  role_definition_name = "FHIR Data Contributor"
  principal_id         = module.base.agent_identity_principal_id
}

resource "azurerm_monitor_diagnostic_setting" "fhir" {
  name                       = "to-log-analytics"
  target_resource_id         = azurerm_healthcare_fhir_service.this.id
  log_analytics_workspace_id = module.base.log_analytics_workspace_id

  enabled_log {
    category = "AuditLogs"
  }
  enabled_metric {
    category = "AllMetrics"
  }
}
