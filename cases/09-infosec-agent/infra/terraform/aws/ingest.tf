# Ingesta de hallazgos de GuardDuty: EventBridge -> Firehose -> S3 (security/alerts/raw/guardduty/).

resource "aws_guardduty_detector" "this" {
  count  = var.enable_guardduty ? 1 : 0
  enable = true
}

data "aws_caller_identity" "current" {}

locals {
  bucket_arn = "arn:aws:s3:::${module.base.bucket_name}"
}

resource "aws_iam_role" "firehose" {
  name = "infosec-${var.env}-firehose"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "firehose.amazonaws.com" }, Condition = { StringEquals = { "sts:ExternalId" = data.aws_caller_identity.current.account_id } } }]
  })
}

data "aws_iam_policy_document" "firehose" {
  statement {
    actions   = ["s3:PutObject", "s3:AbortMultipartUpload", "s3:GetBucketLocation", "s3:ListBucket", "s3:ListBucketMultipartUploads"]
    resources = [local.bucket_arn, "${local.bucket_arn}/security/alerts/*"]
  }
  statement {
    actions   = ["kms:GenerateDataKey", "kms:Decrypt"]
    resources = [module.base.kms_key_arn]
  }
}

resource "aws_iam_role_policy" "firehose" {
  role   = aws_iam_role.firehose.id
  policy = data.aws_iam_policy_document.firehose.json
}

resource "aws_kinesis_firehose_delivery_stream" "guardduty" {
  name        = "infosec-${var.env}-guardduty"
  destination = "extended_s3"

  server_side_encryption {
    enabled  = true
    key_type = "CUSTOMER_MANAGED_CMK"
    key_arn  = module.base.kms_key_arn
  }

  extended_s3_configuration {
    role_arn            = aws_iam_role.firehose.arn
    bucket_arn          = local.bucket_arn
    prefix              = "security/alerts/raw/guardduty/!{timestamp:yyyy}/!{timestamp:MM}/!{timestamp:dd}/"
    error_output_prefix = "security/alerts/errors/guardduty/!{firehose:error-output-type}/"
    buffering_interval  = 300
    buffering_size      = 5
    kms_key_arn         = module.base.kms_key_arn

    processing_configuration {
      enabled = true
      processors {
        type = "AppendDelimiterToRecord"
      }
    }
  }
}

resource "aws_cloudwatch_event_rule" "guardduty" {
  name        = "infosec-${var.env}-guardduty"
  description = "Hallazgos de GuardDuty hacia el agente de seguridad"
  event_pattern = jsonencode({
    source        = ["aws.guardduty"]
    "detail-type" = ["GuardDuty Finding"]
  })
}

resource "aws_iam_role" "events" {
  name = "infosec-${var.env}-events"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "events.amazonaws.com" } }]
  })
}

resource "aws_iam_role_policy" "events" {
  role   = aws_iam_role.events.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Action = ["firehose:PutRecord", "firehose:PutRecordBatch"], Resource = aws_kinesis_firehose_delivery_stream.guardduty.arn }] })
}

resource "aws_cloudwatch_event_target" "guardduty" {
  rule     = aws_cloudwatch_event_rule.guardduty.name
  arn      = aws_kinesis_firehose_delivery_stream.guardduty.arn
  role_arn = aws_iam_role.events.arn
}

variable "enable_guardduty" {
  description = "Crear el detector de GuardDuty (false si ya lo administra la organización)"
  type        = bool
  default     = false
}
