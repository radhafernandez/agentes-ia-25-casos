# Ejecución programada de una acción del agente: EventBridge Scheduler -> Lambda -> AgentCore Runtime.
# Antes de aplicar, desde la carpeta del caso: make package-scheduler-aws (genera build/scheduler).

terraform {
  required_version = ">= 1.7"
  required_providers {
    aws     = { source = "hashicorp/aws", version = ">= 6.18, < 7.0" }
    archive = { source = "hashicorp/archive", version = ">= 2.4, < 3.0" }
  }
}

locals {
  prefix = "${var.name}-${var.env}-${var.job}"
}

data "archive_file" "fn" {
  type        = "zip"
  source_dir  = var.package_dir
  output_path = "${var.package_dir}.zip"
}

resource "aws_iam_role" "fn" {
  name = "${local.prefix}-fn"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "lambda.amazonaws.com" } }]
  })
}

# Grupo de logs creado por Terraform (cifrado y con retención) para no conceder logs:CreateLogGroup
resource "aws_cloudwatch_log_group" "fn" {
  name              = "/aws/lambda/${local.prefix}"
  retention_in_days = 365
  kms_key_id        = var.kms_key_arn
}

data "aws_iam_policy_document" "fn" {
  statement {
    sid       = "InvokeAgent"
    actions   = ["bedrock-agentcore:InvokeAgentRuntime"]
    resources = [var.agent_runtime_arn, "${var.agent_runtime_arn}/*"]
  }
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.fn.arn}:*"]
  }
  statement {
    sid       = "Kms"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [var.kms_key_arn]
  }
  statement {
    sid       = "Dlq"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.dlq.arn]
  }
  statement {
    sid       = "XRay"
    actions   = ["xray:PutTraceSegments", "xray:PutTelemetryRecords"]
    resources = ["*"] # X-Ray no admite permisos a nivel de recurso
  }
}

resource "aws_iam_role_policy" "fn" {
  role   = aws_iam_role.fn.id
  policy = data.aws_iam_policy_document.fn.json
}

resource "aws_sqs_queue" "dlq" {
  name                      = "${local.prefix}-dlq"
  kms_master_key_id         = var.kms_key_arn
  message_retention_seconds = 1209600
}

resource "aws_lambda_function" "fn" {
  function_name                  = local.prefix
  role                           = aws_iam_role.fn.arn
  runtime                        = "python3.12"
  handler                        = "aws_lambda_invoke.handler"
  filename                       = data.archive_file.fn.output_path
  source_code_hash               = data.archive_file.fn.output_base64sha256
  timeout                        = var.timeout_seconds
  memory_size                    = 256
  architectures                  = ["arm64"]
  reserved_concurrent_executions = 1
  kms_key_arn                    = var.kms_key_arn
  dead_letter_config { target_arn = aws_sqs_queue.dlq.arn }
  environment {
    variables = {
      AGENT_RUNTIME_ARN = var.agent_runtime_arn
      PAYLOAD           = jsonencode(var.payload)
    }
  }
  tracing_config { mode = "Active" }
  depends_on = [aws_cloudwatch_log_group.fn]
}

resource "aws_iam_role" "scheduler" {
  name = "${local.prefix}-sched"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "scheduler.amazonaws.com" } }]
  })
}

resource "aws_iam_role_policy" "scheduler" {
  role   = aws_iam_role.scheduler.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Action = "lambda:InvokeFunction", Resource = aws_lambda_function.fn.arn }] })
}

resource "aws_scheduler_schedule" "this" {
  name                         = local.prefix
  schedule_expression          = var.schedule_expression
  schedule_expression_timezone = var.timezone
  state                        = var.enabled ? "ENABLED" : "DISABLED"
  flexible_time_window { mode = "OFF" }
  target {
    arn      = aws_lambda_function.fn.arn
    role_arn = aws_iam_role.scheduler.arn
    retry_policy { maximum_retry_attempts = 2 }
  }
}
