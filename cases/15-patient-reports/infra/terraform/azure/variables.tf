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
  description = "Tag de la imagen del agente en ACR (lo usa el job nocturno)"
  type        = string
  default     = "v1"
}

variable "previsit_practitioners" {
  description = "IDs FHIR de los profesionales cuya agenda recibe resumen previo cada noche"
  type        = list(string)
  default     = ["dr-medina"]
}

variable "public_network_access" {
  description = "Acceso de red público a Foundry, Key Vault, Storage y Container Registry. En prod use false con Private Endpoints (el registro pasa a SKU Premium)."
  type        = bool
  default     = true
}
