# Líder del SOC: aprueba o rechaza la contención propuesta con scripts/soc_lead.py y su sesión de IAM Identity Center.
# El agente nunca ejecuta contención ni aprueba. Referencie esta política en el conjunto de permisos del grupo de
# líderes del SOC (identity/aws-identity-center).
data "aws_iam_policy_document" "soc_lead" {
  statement {
    sid       = "ReadIncidents"
    actions   = ["s3:GetObject"]
    resources = ["${module.base.bucket_arn}/security/incidents/*"]
  }
  statement {
    sid       = "ListIncidents"
    actions   = ["s3:ListBucket"]
    resources = [module.base.bucket_arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["security/incidents/*"]
    }
  }
  statement {
    sid       = "Decide"
    actions   = ["s3:PutObject"]
    resources = ["${module.base.bucket_arn}/security/incidents/*/aprobacion.json"]
  }
  statement {
    sid       = "Kms"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [module.base.kms_key_arn]
  }
}

resource "aws_iam_policy" "soc_lead" {
  name        = "infosec-agent-${var.env}-soc-lead"
  description = "Aprobar o rechazar la contención propuesta en el caso 9 (líder del SOC)"
  policy      = data.aws_iam_policy_document.soc_lead.json
}

output "soc_lead_policy_name" { value = aws_iam_policy.soc_lead.name }
