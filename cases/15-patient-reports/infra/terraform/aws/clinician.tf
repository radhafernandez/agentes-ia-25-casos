# Rol clínico: el médico firman o rechazan reportes y confirman laboratorios con scripts/clinician.py y su sesión de IAM Identity Center.
# La firma no es herramienta ni acción del agente. Referencie esta política en el conjunto de permisos del grupo clínico
# (identity/aws-identity-center) y cargue config/profesionales.json (identidad -> Practitioner) como administrador.
data "aws_iam_policy_document" "clinician" {
  statement {
    sid       = "ReadCase"
    actions   = ["s3:GetObject"]
    resources = ["${module.base.bucket_arn}/reports/*", "${module.base.bucket_arn}/config/profesionales.json"]
  }
  statement {
    sid       = "ListCase"
    actions   = ["s3:ListBucket"]
    resources = [module.base.bucket_arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["reports/*"]
    }
  }
  statement {
    sid       = "WriteDecisions"
    actions   = ["s3:PutObject"]
    resources = ["${module.base.bucket_arn}/reports/*"]
  }
  statement {
    sid       = "Kms"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [module.base.kms_key_arn]
  }
  statement {
    sid       = "FhirWrite"
    actions   = ["healthlake:ReadResource", "healthlake:CreateResource"]
    resources = [local.fhir_arn]
  }
}

resource "aws_iam_policy" "clinician" {
  name        = "patient-reports-${var.env}-clinician"
  description = "Rol clínico del caso 15: firmar y registrar en la historia con la identidad del médico"
  policy      = data.aws_iam_policy_document.clinician.json
}

output "clinician_policy_name" { value = aws_iam_policy.clinician.name }
