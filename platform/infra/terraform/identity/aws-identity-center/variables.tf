variable "region" {
  description = "Región donde está habilitado IAM Identity Center"
  type        = string
  default     = "us-east-1"
}

variable "assignments" {
  description = <<-EOT
    Conjuntos de permisos por audiencia. La clave es el nombre del conjunto (máximo 32 caracteres).
    group_display_name: nombre del grupo de Entra ID sincronizado; account_ids: cuentas donde se asigna;
    policy_names: políticas <caso>-<ambiente>-invoke que crean los casos (salida invoke_policy_name).
  EOT
  type = map(object({
    group_display_name = string
    account_ids        = list(string)
    policy_names       = list(string)
    description        = optional(string, "Uso de agentes de IA")
    session_duration   = optional(string, "PT8H")
  }))
  validation {
    condition     = alltrue([for k, _ in var.assignments : length(k) <= 32 && can(regex("^[A-Za-z0-9+=,.@-]+$", k))])
    error_message = "El nombre del conjunto de permisos admite hasta 32 caracteres: letras, dígitos y +=,.@-"
  }
}
