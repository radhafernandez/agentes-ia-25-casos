# Escaneo periódico: Azure Container Apps Job con la misma imagen del agente
# (python -m buysell_agent.jobs scan) y la identidad administrada del agente.

resource "azurerm_container_app_environment" "jobs" {
  name                       = "cae-buy-sell-agent-${var.env}"
  location                   = var.location
  resource_group_name        = module.base.resource_group_name
  log_analytics_workspace_id = module.base.log_analytics_workspace_id
}

resource "azurerm_role_assignment" "agent_acr_pull" {
  scope                = azurerm_container_registry.acr.id
  role_definition_name = "AcrPull"
  principal_id         = module.base.agent_identity_principal_id
}

resource "azurerm_container_app_job" "scan" {
  name                         = "job-buysell-scan-${var.env}"
  location                     = var.location
  resource_group_name          = module.base.resource_group_name
  container_app_environment_id = azurerm_container_app_environment.jobs.id
  replica_timeout_in_seconds   = 1800
  replica_retry_limit          = 1

  schedule_trigger_config {
    cron_expression          = var.scan_cron
    parallelism              = 1
    replica_completion_count = 1
  }

  identity {
    type         = "UserAssigned"
    identity_ids = [module.base.agent_identity_id]
  }

  registry {
    server   = azurerm_container_registry.acr.login_server
    identity = module.base.agent_identity_id
  }

  template {
    container {
      name    = "scan"
      image   = "${azurerm_container_registry.acr.login_server}/buy-sell-agent:${var.image_tag}"
      cpu     = 0.5
      memory  = "1Gi"
      command = ["python", "-m", "buysell_agent.jobs", "scan"]
      env {
        name  = "AGENT_CLOUD"
        value = "azure"
      }
      env {
        name  = "AGENT_PROFILE"
        value = var.agent_profile
      }
      env {
        name  = "AZURE_CLIENT_ID"
        value = module.base.agent_identity_client_id
      }
      env {
        name  = "FOUNDRY_PROJECT_ENDPOINT"
        value = module.base.foundry_project_endpoint
      }
      env {
        name  = "AGENT_MODEL_ID"
        value = "principal"
      }
      env {
        name  = "AGENT_FAST_MODEL_ID"
        value = "rapido"
      }
      env {
        name  = "AZURE_STORAGE_ACCOUNT_URL"
        value = module.base.storage_account_url
      }
      env {
        name  = "AGENT_CONTAINER"
        value = module.base.storage_container
      }
      env {
        name  = "SEC_USER_AGENT"
        value = var.sec_user_agent
      }
    }
  }
}

variable "image_tag" {
  type    = string
  default = "local"
}

variable "agent_profile" {
  type    = string
  default = "buy"
}

variable "sec_user_agent" {
  description = "Nombre de la empresa y correo de contacto para EDGAR"
  type        = string
}

variable "scan_cron" {
  description = "Cron en UTC"
  type        = string
  default     = "*/30 11-23 * * 1-5"
}
