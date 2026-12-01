# Caso 21 en AWS: modelo revisor, destino de publicación, secreto de WordPress (sin valor en el estado) y rol de editor.
# Valor del secreto: aws secretsmanager put-secret-value --secret-id <arn> --secret-string file://<archivo>   (contenido: {"url":"https://...","user":"...","app_password":"..."})

variable "review_model_id" {
  description = "Perfil de inferencia del verificador de hechos: un modelo distinto del redactor (vacío: el modelo rápido)"
  type        = string
  default     = ""
}

variable "publish_target" {
  description = "local (exporta HTML al almacenamiento) o wordpress"
  type        = string
  default     = "local"
  validation {
    condition     = contains(["local", "wordpress"], var.publish_target)
    error_message = "publish_target: local o wordpress."
  }
}

# El runtime no recibe el secreto de WordPress: publicar lo hace el editor (scripts/editor.py) con su identidad.
locals {
  writer_env = var.review_model_id == "" ? {} : { AGENT_REVIEW_MODEL_ID = var.review_model_id }
}

resource "aws_secretsmanager_secret" "wordpress" {
  # checkov:skip=CKV2_AWS_57:Contraseña de aplicación emitida por WordPress; se rota en WordPress (runbook)
  count                   = var.publish_target == "wordpress" ? 1 : 0
  name                    = "writing-assistant/${var.env}/wordpress"
  description             = "Credencial de WordPress (usuario con rol Autor o Editor y contraseña de aplicación)"
  kms_key_id              = module.base.kms_key_arn
  recovery_window_in_days = 7
}

# El editor ejecuta scripts/editor.py con su sesión de IAM Identity Center: aprueba y publica (el agente no puede).
# Referencie esta política en el conjunto de permisos del grupo editorial (identity/aws-identity-center).
data "aws_iam_policy_document" "editor" {
  statement {
    sid       = "ReadWriting"
    actions   = ["s3:GetObject"]
    resources = ["${module.base.bucket_arn}/writing/*"]
  }
  statement {
    sid       = "ListWriting"
    actions   = ["s3:ListBucket"]
    resources = [module.base.bucket_arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["writing/*"]
    }
  }
  statement {
    sid       = "WriteEditorial"
    actions   = ["s3:PutObject"]
    resources = ["${module.base.bucket_arn}/writing/pieces/*", "${module.base.bucket_arn}/writing/briefs/*", "${module.base.bucket_arn}/writing/audit/*"]
  }
  statement {
    sid       = "Kms"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [module.base.kms_key_arn]
  }
  dynamic "statement" {
    for_each = var.publish_target == "wordpress" ? [1] : []
    content {
      sid       = "WordPressSecret"
      actions   = ["secretsmanager:GetSecretValue"]
      resources = [aws_secretsmanager_secret.wordpress[0].arn]
    }
  }
}

resource "aws_iam_policy" "editor" {
  name        = "writing-assistant-${var.env}-editor"
  description = "Editor del caso 21: aprobar esquemas y piezas, y publicar"
  policy      = data.aws_iam_policy_document.editor.json
}

output "editor_policy_name" { value = aws_iam_policy.editor.name }
output "wordpress_secret_arn" { value = one(aws_secretsmanager_secret.wordpress[*].arn) }
