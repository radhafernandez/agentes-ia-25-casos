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

variable "fhir_service_id" {
  description = "ID de recurso del servicio FHIR de la HCE (vacío = precalificación deshabilitada)"
  type        = string
  default     = ""
}

variable "fhir_base_url" {
  type    = string
  default = ""
}

variable "image_tag" {
  description = "Tag de la imagen del agente en ACR (lo usa el job diario)"
  type        = string
  default     = "v1"
}

variable "public_network_access" {
  description = "Acceso de red público a Foundry, Key Vault, Storage y Container Registry. En prod use false con Private Endpoints (el registro pasa a SKU Premium)."
  type        = bool
  default     = true
}
