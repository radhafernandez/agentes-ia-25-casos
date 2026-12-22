# Ejecución programada: Azure Container Apps Job con la imagen del agente
# (python -m agentkit.jobs <paquete> <acción>) y la identidad administrada del agente.

terraform {
  required_version = ">= 1.7"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = ">= 4.40, < 6.0" }
  }
}

locals {
  environment_id = var.container_app_environment_id == "" ? azurerm_container_app_environment.jobs[0].id : var.container_app_environment_id
}

# Varios trabajos del mismo caso comparten entorno: el primero lo crea y los demás reciben su id.
resource "azurerm_container_app_environment" "jobs" {
  count                      = var.container_app_environment_id == "" ? 1 : 0
  name                       = "cae-${var.name}-${var.env}"
  location                   = var.location
  resource_group_name        = var.resource_group_name
  log_analytics_workspace_id = var.log_analytics_workspace_id
}

resource "azurerm_role_assignment" "acr_pull" {
  count                = var.create_acr_pull ? 1 : 0
  scope                = var.acr_id
  role_definition_name = "AcrPull"
  principal_id         = var.identity_principal_id
}

resource "azurerm_container_app_job" "this" {
  name                         = substr("job-${var.name}-${var.job}-${var.env}", 0, 32)
  location                     = var.location
  resource_group_name          = var.resource_group_name
  container_app_environment_id = local.environment_id
  replica_timeout_in_seconds   = var.timeout_seconds
  replica_retry_limit          = 1

  schedule_trigger_config {
    cron_expression          = var.cron
    parallelism              = 1
    replica_completion_count = 1
  }

  identity {
    type         = "UserAssigned"
    identity_ids = [var.identity_id]
  }

  registry {
    server   = var.acr_login_server
    identity = var.identity_id
  }

  template {
    container {
      name    = "job"
      image   = var.image
      cpu     = 0.5
      memory  = "1Gi"
      command = var.command
      dynamic "env" {
        for_each = var.environment
        content {
          name  = env.key
          value = env.value
        }
      }
    }
  }

  depends_on = [azurerm_role_assignment.acr_pull]
}
