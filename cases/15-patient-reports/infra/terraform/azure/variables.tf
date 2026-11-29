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
