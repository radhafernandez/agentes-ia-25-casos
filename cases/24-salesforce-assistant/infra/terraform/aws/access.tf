# Acceso de personas y aplicaciones al agente. Modelo completo y pasos: docs/identidad.md.
#
# Ruta A (personas, recomendada): IAM Identity Center federado con Microsoft Entra ID. El conjunto de permisos de
#   platform/infra/terraform/identity/aws-identity-center referencia por nombre la política invoke_policy_name.
#   Invocación con SigV4 (CLI, SDK, consola); compatible con las tareas programadas.
# Ruta B (aplicaciones con token de usuario): autorizador JWT de AgentCore con Entra ID (oidc_discovery_url y
#   oidc_allowed_audience). Un runtime acepta SigV4 o JWT, no ambos: con la ruta B, SigV4 deja de funcionar.

variable "oidc_allowed_audience" {
  description = "Audiencias aceptadas por el autorizador JWT. Entra ID con tokens v2: [\"<client-id>\"]; v1: [\"api://<app>\"]"
  type        = list(string)
  default     = []
}

variable "invoker_read_prefixes" {
  description = "Prefijos del bucket que los usuarios pueden leer (ej. salidas para descargar). Vacío: solo invocar"
  type        = list(string)
  default     = []
}

data "aws_iam_policy_document" "invoke" {
  statement {
    sid       = "InvokeAgent"
    actions   = ["bedrock-agentcore:InvokeAgentRuntime"]
    resources = [aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn, "${aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn}/*"]
  }
  dynamic "statement" {
    for_each = length(var.invoker_read_prefixes) > 0 ? [1] : []
    content {
      sid       = "ReadOutputs"
      actions   = ["s3:GetObject"]
      resources = [for p in var.invoker_read_prefixes : "${module.base.bucket_arn}/${p}*"]
    }
  }
  dynamic "statement" {
    for_each = length(var.invoker_read_prefixes) > 0 ? [1] : []
    content {
      sid       = "ListOutputs"
      actions   = ["s3:ListBucket"]
      resources = [module.base.bucket_arn]
      condition {
        test     = "StringLike"
        variable = "s3:prefix"
        values   = [for p in var.invoker_read_prefixes : "${p}*"]
      }
    }
  }
  dynamic "statement" {
    for_each = length(var.invoker_read_prefixes) > 0 ? [1] : []
    content {
      sid       = "DecryptOutputs"
      actions   = ["kms:Decrypt"]
      resources = [module.base.kms_key_arn]
    }
  }
}

# Política administrada del cliente: el conjunto de permisos la referencia por nombre (debe existir en cada cuenta asignada)
resource "aws_iam_policy" "invoke" {
  name        = "${replace(aws_bedrockagentcore_agent_runtime.agent.agent_runtime_name, "_", "-")}-invoke"
  description = "Invocar el agente ${aws_bedrockagentcore_agent_runtime.agent.agent_runtime_name} (usuarios de IAM Identity Center o roles)"
  policy      = data.aws_iam_policy_document.invoke.json
}

resource "terraform_data" "auth_mode" {
  lifecycle {
    precondition {
      condition     = var.oidc_discovery_url == "" || length(var.oidc_allowed_audience) + length(var.oidc_allowed_clients) > 0
      error_message = "Con oidc_discovery_url indique oidc_allowed_audience (Entra ID) u oidc_allowed_clients."
    }
    precondition {
      condition     = var.oidc_discovery_url == ""
      error_message = "Este caso tiene tareas programadas que invocan el runtime con SigV4: use la ruta A (IAM Identity Center), no el autorizador JWT."
    }
  }
}

output "invoke_policy_name" { value = aws_iam_policy.invoke.name }
output "invoke_policy_arn" { value = aws_iam_policy.invoke.arn }
