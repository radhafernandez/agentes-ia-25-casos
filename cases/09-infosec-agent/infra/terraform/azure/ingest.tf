# Ingesta de Defender for Cloud: exportación continua de alertas al espacio de Log Analytics del caso;
# el agente consulta la tabla SecurityAlert (también la usa Microsoft Sentinel).

data "azurerm_subscription" "current" {}

data "azurerm_log_analytics_workspace" "this" {
  name                = "log-infosec-agent-${var.env}"
  resource_group_name = module.base.resource_group_name
  depends_on          = [module.base]
}

resource "azurerm_security_center_automation" "alerts" {
  name                = "infosec-${var.env}-export"
  location            = var.location
  resource_group_name = module.base.resource_group_name
  scopes              = [data.azurerm_subscription.current.id]

  action {
    type        = "Workspace"
    resource_id = module.base.log_analytics_workspace_id
  }

  source {
    event_source = "Alerts"
  }
}

resource "azurerm_role_assignment" "agent_logs_reader" {
  scope                = module.base.log_analytics_workspace_id
  role_definition_name = "Log Analytics Reader"
  principal_id         = module.base.agent_identity_principal_id
}

output "log_analytics_workspace_guid" { value = data.azurerm_log_analytics_workspace.this.workspace_id }
