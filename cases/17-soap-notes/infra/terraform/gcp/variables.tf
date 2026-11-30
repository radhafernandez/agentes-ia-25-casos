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

variable "soap_language" {
  type    = string
  default = "es-US"
}

variable "speech_location" {
  description = "Ubicación de Speech-to-Text v2 con Chirp (us o eu)"
  type        = string
  default     = "us"
}

variable "model_location" {
  description = "Región de los modelos si difiere de region (ej. global para modelos que solo se ofrecen en el endpoint global)"
  type        = string
  default     = ""
}
