variable "subscription_id" { type = string }

variable "location" {
  type    = string
  default = "eastus2"
}

variable "env" {
  type    = string
  default = "dev"
}

variable "model_deployments" {
  description = "Implementaciones de modelos (clave = nombre de la implementación = AGENT_MODEL_ID)"
  type = map(object({
    format   = string
    name     = string
    version  = string
    sku      = optional(string, "GlobalStandard")
    capacity = optional(number, 50)
  }))
}

# ---------- base de datos ----------
variable "create_database" {
  description = "Crear el servidor de ejemplo. false = usar uno existente (db_host)"
  type        = bool
  default     = true
}

variable "db_name" {
  type    = string
  default = "distribuidora"
}

variable "db_version" {
  type    = string
  default = "17"
}

variable "db_sku" {
  description = "B_Standard_B1ms para desarrollo; GP_Standard_D2ds_v5 o superior en producción"
  type        = string
  default     = "B_Standard_B1ms"
}

variable "db_admin_principal_name" {
  description = "UPN del usuario, nombre del grupo o de la aplicación que será administrador de Entra del servidor"
  type        = string
}

variable "db_admin_principal_type" {
  type    = string
  default = "User"
}

variable "db_admin_object_id" {
  description = "Object ID del administrador. Vacío = quien ejecuta Terraform"
  type        = string
  default     = ""
}

variable "admin_ip_addresses" {
  description = "IP públicas desde las que el administrador ejecuta scripts/seed.py"
  type        = list(string)
  default     = []
}

variable "db_host" {
  description = "FQDN de un servidor existente cuando create_database = false"
  type        = string
  default     = ""
}

variable "image_tag" {
  description = "Tag de la imagen del agente en ACR (lo usa el job de revisión semanal)"
  type        = string
  default     = "v1"
}

variable "public_network_access" {
  description = "Acceso de red público a Foundry, Key Vault, Storage y Container Registry. En prod use false con Private Endpoints (el registro pasa a SKU Premium)."
  type        = bool
  default     = true
}
