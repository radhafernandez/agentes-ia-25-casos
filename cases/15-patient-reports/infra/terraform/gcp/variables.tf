variable "project_id" { type = string }

variable "region" {
  type    = string
  default = "us-central1"
}

variable "env" {
  type    = string
  default = "dev"
}

variable "model_id" {
  description = "ID del modelo principal en Model Garden (ej. el Gemini Pro vigente o un Claude disponible en Agent Platform)"
  type        = string
}

variable "fast_model_id" {
  description = "ID del modelo rápido (ej. el Gemini Flash vigente)"
  type        = string
}

variable "extra_env" {
  description = "Variables de entorno adicionales del caso"
  type        = map(string)
  default     = {}
}

variable "previsit_practitioners" {
  description = "IDs FHIR de los profesionales cuya agenda recibe resumen previo cada noche"
  type        = list(string)
  default     = ["dr-medina"]
}

variable "model_location" {
  description = "Región de los modelos si difiere de region (ej. global para modelos que solo se ofrecen en el endpoint global)"
  type        = string
  default     = ""
}
