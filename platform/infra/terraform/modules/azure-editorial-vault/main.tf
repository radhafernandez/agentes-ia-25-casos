# Key Vault editorial: guarda credenciales que solo usan personas (WordPress en los casos 21 y 23).
# Está separado del Key Vault del agente porque la identidad del agente lee todos los secretos de ese vault: aquí no
# tiene ningún rol, así que el agente no puede leer la credencial ni publicar por su cuenta.
# Valor del secreto (quien esté en secret_officer_object_ids): az keyvault secret set --vault-name <name> -n wp-credentials --file <archivo>   (contenido: <json>)

terraform {
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = ">= 4.40, < 6.0" }
  }
}

variable "name" { type = string }
variable "env" { type = string }
variable "location" { type = string }
variable "resource_group_name" { type = string }

variable "reader_group_object_ids" {
  description = "Grupos de Entra ID que leen los secretos (editores)"
  type        = list(string)
  default     = []
}

variable "secret_officer_object_ids" {
  description = "Personas o grupos que cargan y rotan los secretos"
  type        = list(string)
  default     = []
}

variable "allowed_ip_ranges" {
  description = "Rangos públicos desde los que los editores usan el vault (vacío: sin restricción de red, solo Entra ID)"
  type        = list(string)
  default     = []
}

data "azurerm_client_config" "current" {}

locals {
  compact = substr("kved${replace(var.name, "-", "")}", 0, 14)
}

resource "azurerm_key_vault" "this" {
  # checkov:skip=CKV2_AZURE_32:Lo usan editores desde sus equipos; sin endpoint privado, con RBAC de Entra ID y allowed_ip_ranges en prod
  # checkov:skip=CKV_AZURE_189:Acceso público necesario para los editores; se restringe con allowed_ip_ranges
  name                          = "${local.compact}${substr(var.env, 0, 4)}${substr(md5(data.azurerm_client_config.current.subscription_id), 0, 6)}"
  location                      = var.location
  resource_group_name           = var.resource_group_name
  tenant_id                     = data.azurerm_client_config.current.tenant_id
  sku_name                      = "standard"
  rbac_authorization_enabled    = true
  purge_protection_enabled      = var.env == "prod"
  soft_delete_retention_days    = 30
  public_network_access_enabled = true

  network_acls {
    default_action = length(var.allowed_ip_ranges) > 0 ? "Deny" : "Allow"
    bypass         = "None"
    ip_rules       = var.allowed_ip_ranges
  }
}

resource "azurerm_role_assignment" "reader" {
  for_each             = toset(var.reader_group_object_ids)
  scope                = azurerm_key_vault.this.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = each.value
  principal_type       = "Group"
}

resource "azurerm_role_assignment" "officer" {
  for_each             = toset(var.secret_officer_object_ids)
  scope                = azurerm_key_vault.this.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = each.value
}

output "id" { value = azurerm_key_vault.this.id }
output "name" { value = azurerm_key_vault.this.name }
output "uri" { value = azurerm_key_vault.this.vault_uri }
