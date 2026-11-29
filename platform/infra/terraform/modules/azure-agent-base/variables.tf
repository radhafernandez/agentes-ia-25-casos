variable "name" {
  description = "Nombre corto del caso (ej. investment-memo)"
  type        = string
  validation {
    condition     = can(regex("^[a-z0-9-]{3,20}$", var.name))
    error_message = "Use 3 a 20 caracteres en minúsculas, números o guiones."
  }
}

variable "env" {
  description = "dev, staging o prod"
  type        = string
  validation {
    condition     = contains(["dev", "staging", "prod"], var.env)
    error_message = "env debe ser dev, staging o prod."
  }
}

variable "location" {
  description = "Región de Azure (verifique disponibilidad de los modelos en Foundry)"
  type        = string
  default     = "eastus2"
}

variable "model_deployments" {
  description = <<-EOT
    Implementaciones de modelos en Foundry. La clave es el nombre de la implementación
    (el valor de AGENT_MODEL_ID). Consulte nombre, versión y SKU vigentes en el catálogo
    del portal de Foundry antes de aplicar.
  EOT
  type = map(object({
    format   = string
    name     = string
    version  = string
    sku      = optional(string, "GlobalStandard")
    capacity = optional(number, 50)
  }))
  default = {}
}

variable "public_network_access" {
  description = "Permitir acceso público. En prod use false con Private Endpoints."
  type        = bool
  default     = true
}

variable "log_retention_days" {
  type    = number
  default = 90
}

variable "tags" {
  type    = map(string)
  default = {}
}
