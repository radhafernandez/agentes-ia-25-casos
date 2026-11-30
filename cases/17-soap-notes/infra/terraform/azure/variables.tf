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
