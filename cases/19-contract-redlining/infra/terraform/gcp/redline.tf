# Variables propias del caso 19 (gateway, autoría del redline y escalamiento).

variable "entra_tenant_id" {
  description = "ID del inquilino de Microsoft Entra ID (los abogados inician sesión en Word con esa cuenta)"
  type        = string
}

variable "entra_audience" {
  description = "Audiencias aceptadas, separadas por coma: api://<host-del-gateway>/<client-id> (tokens v1) y <client-id> (tokens v2)"
  type        = string
}

variable "allowed_origins" {
  description = "Orígenes adicionales para CORS (el panel se sirve desde el mismo gateway, así que normalmente queda vacío)"
  type        = string
  default     = ""
}

variable "redline_author" {
  description = "Autor de los cambios controlados y comentarios en Word"
  type        = string
  default     = "Asistente de contratos (IA)"
}

variable "escalation_webhook_url" {
  description = "Webhook de Teams, Slack o Google Chat para escalamientos al abogado senior (vacío: solo tarea en el almacenamiento)"
  type        = string
  default     = ""
}
