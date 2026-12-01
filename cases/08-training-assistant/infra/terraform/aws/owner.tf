# Dueño del contenido: publica cursos con scripts/owner.py usando su sesión de IAM Identity Center (el agente no puede).
# Referencie esta política en el conjunto de permisos del grupo dueño del contenido (identity/aws-identity-center).
data "aws_iam_policy_document" "owner" {
  statement {
    sid       = "ReadCourses"
    actions   = ["s3:GetObject"]
    resources = ["${module.base.bucket_arn}/training/courses/*", "${module.base.bucket_arn}/training/reports/*"]
  }
  statement {
    sid       = "ListCourses"
    actions   = ["s3:ListBucket"]
    resources = [module.base.bucket_arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["training/courses/*", "training/reports/*"]
    }
  }
  statement {
    sid       = "PublishCourse"
    actions   = ["s3:PutObject"]
    resources = ["${module.base.bucket_arn}/training/courses/*/course.json"]
  }
  statement {
    sid       = "Kms"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [module.base.kms_key_arn]
  }
}

resource "aws_iam_policy" "owner" {
  name        = "training-assistant-${var.env}-owner"
  description = "Publicar cursos del caso 8 (dueño del contenido)"
  policy      = data.aws_iam_policy_document.owner.json
}

output "owner_policy_name" { value = aws_iam_policy.owner.name }
