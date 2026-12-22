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

variable "image_tag" {
  description = "Tag de la imagen del agente en ACR (lo usan los jobs programados)"
  type        = string
  default     = "v1"
}

variable "soap_language" {
  type    = string
  default = "es-US"
}

variable "public_network_access" {
  description = "Acceso de red público a Foundry, Key Vault, Storage y Container Registry. En prod use false con Private Endpoints (el registro pasa a SKU Premium)."
  type        = bool
  default     = true
}
