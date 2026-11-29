variable "name" {
  description = "Nombre corto del caso, en minúsculas y guiones (ej. investment-memo)"
  type        = string
  validation {
    condition     = can(regex("^[a-z0-9-]{3,30}$", var.name))
    error_message = "Use 3 a 30 caracteres en minúsculas, números o guiones."
  }
}

variable "env" {
  description = "Ambiente: dev, staging o prod"
  type        = string
  validation {
    condition     = contains(["dev", "staging", "prod"], var.env)
    error_message = "env debe ser dev, staging o prod."
  }
}

variable "model_resource_arns" {
  description = "ARNs de modelos o perfiles de inferencia que el agente puede invocar (mínimo privilegio)"
  type        = list(string)
}

variable "pii_entities_to_anonymize" {
  description = "Tipos de PII que Bedrock Guardrails anonimiza en las salidas"
  type        = list(string)
  default     = ["EMAIL", "PHONE", "CREDIT_DEBIT_CARD_NUMBER", "US_SOCIAL_SECURITY_NUMBER"]
}

variable "log_retention_days" {
  description = "Retención de logs en CloudWatch"
  type        = number
  default     = 365
}

variable "noncurrent_retention_days" {
  description = "Días que se conservan versiones anteriores de objetos en S3"
  type        = number
  default     = 90
}

variable "tags" {
  description = "Etiquetas adicionales"
  type        = map(string)
  default     = {}
}

variable "access_log_bucket" {
  description = "Bucket central de logs de acceso S3 (recomendado en prod)"
  type        = string
  default     = ""
}
