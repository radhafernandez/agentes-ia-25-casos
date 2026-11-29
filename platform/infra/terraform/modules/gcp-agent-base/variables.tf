variable "project_id" {
  description = "ID del proyecto de Google Cloud"
  type        = string
}

variable "region" {
  description = "Región (ej. us-central1). Verifique disponibilidad de los modelos elegidos."
  type        = string
  default     = "us-central1"
}

variable "name" {
  description = "Nombre corto del caso (ej. investment-memo)"
  type        = string
  validation {
    condition     = can(regex("^[a-z0-9-]{3,22}$", var.name))
    error_message = "Use 3 a 22 caracteres en minúsculas, números o guiones."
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

variable "extra_apis" {
  description = "APIs adicionales que el caso necesita (ej. documentai.googleapis.com)"
  type        = list(string)
  default     = []
}

variable "extra_agent_roles" {
  description = "Roles adicionales para la cuenta de servicio del agente"
  type        = list(string)
  default     = []
}

variable "enable_model_armor" {
  description = "Crear plantilla de Model Armor para filtrar inyección y datos sensibles"
  type        = bool
  default     = true
}

variable "labels" {
  type    = map(string)
  default = {}
}

variable "access_log_bucket" {
  description = "Bucket central de logs de acceso (recomendado en prod)"
  type        = string
  default     = ""
}
