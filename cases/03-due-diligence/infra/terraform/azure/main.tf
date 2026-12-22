# Caso 3 en Azure: base común (Foundry, almacenamiento, identidad, observabilidad) +
# Azure Container Registry para la imagen del hosted agent.
# El hosted agent se registra en Foundry Agent Service con scripts/register_hosted_agent.py
# (el registro de hosted agents se gestiona por el plano de datos del proyecto, no por ARM).

terraform {
  required_version = ">= 1.7"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = ">= 4.40, < 6.0" }
  }
  # backend "azurerm" {
  #   resource_group_name  = "<rg-estado>"
  #   storage_account_name = "<cuenta-estado>"
  #   container_name       = "tfstate"
  #   key                  = "agentes/due-diligence.tfstate"
  #   use_azuread_auth     = true
  # }
}

provider "azurerm" {
  features {}
  subscription_id     = var.subscription_id
  storage_use_azuread = true
}

module "base" {
  source                = "../../../../../platform/infra/terraform/modules/azure-agent-base"
  name                  = "due-diligence"
  env                   = var.env
  location              = var.location
  model_deployments     = var.model_deployments
  public_network_access = var.public_network_access
}

resource "azurerm_container_registry" "acr" {
  name                          = "acr${replace("due-diligence-${var.env}", "-", "")}${module.base.name_suffix}"
  resource_group_name           = module.base.resource_group_name
  location                      = var.location
  sku                           = var.public_network_access ? "Standard" : "Premium"
  admin_enabled                 = false
  public_network_access_enabled = var.public_network_access
}

# El proyecto de Foundry descarga la imagen con su identidad administrada
data "azurerm_cognitive_account" "foundry" {
  name                = split("/", module.base.foundry_account_id)[8]
  resource_group_name = module.base.resource_group_name
}

resource "azurerm_role_assignment" "foundry_acr_pull" {
  scope                = azurerm_container_registry.acr.id
  role_definition_name = "AcrPull"
  principal_id         = data.azurerm_cognitive_account.foundry.identity[0].principal_id
}

# OCR de PDFs escaneados: Document Intelligence está incluido en la cuenta AIServices de Foundry
resource "azurerm_role_assignment" "agent_docintel" {
  scope                = module.base.foundry_account_id
  role_definition_name = "Cognitive Services User"
  principal_id         = module.base.agent_identity_principal_id
}
