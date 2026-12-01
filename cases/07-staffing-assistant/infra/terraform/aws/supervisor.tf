# Supervisor de operaciones: aprueba o rechaza el horario propuesto con scripts/supervisor.py y su sesión de IAM Identity Center.
# El agente no puede aprobar. Referencie esta política en el conjunto de permisos del grupo de supervisores
# (identity/aws-identity-center).
data "aws_iam_policy_document" "supervisor" {
  statement {
    sid       = "ReadSchedules"
    actions   = ["s3:GetObject"]
    resources = ["${module.base.bucket_arn}/staffing/schedules/*"]
  }
  statement {
    sid       = "ListSchedules"
    actions   = ["s3:ListBucket"]
    resources = [module.base.bucket_arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["staffing/schedules/*"]
    }
  }
  statement {
    sid       = "Decide"
    actions   = ["s3:PutObject"]
    resources = [for f in ["aprobacion.json", "aprobado.json", "notificaciones_aprobadas.json"] : "${module.base.bucket_arn}/staffing/schedules/*/${f}"]
  }
  statement {
    sid       = "Kms"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [module.base.kms_key_arn]
  }
}

resource "aws_iam_policy" "supervisor" {
  name        = "staffing-assistant-${var.env}-supervisor"
  description = "Aprobar o rechazar el horario propuesto en el caso 7 (supervisor de operaciones)"
  policy      = data.aws_iam_policy_document.supervisor.json
}

output "supervisor_policy_name" { value = aws_iam_policy.supervisor.name }
