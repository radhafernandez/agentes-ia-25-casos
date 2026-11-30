# Amazon Transcribe Call Analytics: lee las grabaciones de qa/inbox/voice/ y escribe la transcripción (con PII redactada)
# en qa/raw/aws/, cifrada con la llave del caso. El runtime solo puede iniciar y consultar trabajos y pasar este rol.

data "aws_iam_policy_document" "transcribe_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["transcribe.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "transcribe_data" {
  statement {
    sid       = "ReadRecordings"
    actions   = ["s3:GetObject"]
    resources = ["${module.base.bucket_arn}/qa/inbox/voice/*"]
  }
  statement {
    sid       = "WriteTranscripts"
    actions   = ["s3:PutObject"]
    resources = ["${module.base.bucket_arn}/qa/raw/aws/*"]
  }
  statement {
    sid       = "ListBucket"
    actions   = ["s3:ListBucket"]
    resources = [module.base.bucket_arn]
  }
  statement {
    sid       = "UseCaseKey"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey", "kms:Encrypt", "kms:CreateGrant", "kms:DescribeKey"]
    resources = [module.base.kms_key_arn]
  }
}

resource "aws_iam_role" "transcribe" {
  name               = "call-center-qa-${var.env}-transcribe"
  assume_role_policy = data.aws_iam_policy_document.transcribe_assume.json
}

resource "aws_iam_role_policy" "transcribe" {
  name   = "data-access"
  role   = aws_iam_role.transcribe.id
  policy = data.aws_iam_policy_document.transcribe_data.json
}

data "aws_iam_policy_document" "runtime_transcribe" {
  statement {
    sid       = "CallAnalyticsJobs"
    actions   = ["transcribe:StartCallAnalyticsJob", "transcribe:GetCallAnalyticsJob"]
    resources = ["*"] # Transcribe no admite ARN de recurso para trabajos de Call Analytics
  }
  statement {
    sid       = "PassTranscribeRole"
    actions   = ["iam:PassRole"]
    resources = [aws_iam_role.transcribe.arn]
  }
}

resource "aws_iam_role_policy" "runtime_transcribe" {
  name   = "transcribe-call-analytics"
  role   = module.base.runtime_role_name
  policy = data.aws_iam_policy_document.runtime_transcribe.json
}
