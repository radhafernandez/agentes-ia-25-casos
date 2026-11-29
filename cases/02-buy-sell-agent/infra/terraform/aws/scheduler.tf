# Escaneo periódico de la cobertura: EventBridge Scheduler -> Lambda -> AgentCore Runtime.
# Antes de aplicar: make package-scheduler-aws

data "archive_file" "scan" {
  type        = "zip"
  source_dir  = "${path.module}/../../../build/scheduler"
  output_path = "${path.module}/../../../build/scheduler.zip"
}

resource "aws_iam_role" "scan_lambda" {
  name = "buy-sell-agent-${var.env}-scan"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "lambda.amazonaws.com" } }]
  })
}

resource "aws_iam_role_policy" "scan_lambda" {
  role = aws_iam_role.scan_lambda.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["bedrock-agentcore:InvokeAgentRuntime"], Resource = ["${aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn}", "${aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn}/*"] },
      { Effect = "Allow", Action = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"], Resource = "*" },
      { Effect = "Allow", Action = ["kms:Decrypt", "kms:GenerateDataKey"], Resource = module.base.kms_key_arn },
      { Effect = "Allow", Action = ["sqs:SendMessage"], Resource = aws_sqs_queue.scan_dlq.arn },
      { Effect = "Allow", Action = ["xray:PutTraceSegments", "xray:PutTelemetryRecords"], Resource = "*" }
    ]
  })
}

resource "aws_sqs_queue" "scan_dlq" {
  name                      = "buy-sell-agent-${var.env}-scan-dlq"
  kms_master_key_id         = module.base.kms_key_arn
  message_retention_seconds = 1209600
}

resource "aws_lambda_function" "scan" {
  function_name                  = "buy-sell-agent-${var.env}-scan"
  role                           = aws_iam_role.scan_lambda.arn
  runtime                        = "python3.12"
  handler                        = "aws_lambda_scan.handler"
  filename                       = data.archive_file.scan.output_path
  source_code_hash               = data.archive_file.scan.output_base64sha256
  timeout                        = 900
  memory_size                    = 256
  architectures                  = ["arm64"]
  reserved_concurrent_executions = 1
  kms_key_arn                    = module.base.kms_key_arn
  dead_letter_config { target_arn = aws_sqs_queue.scan_dlq.arn }
  environment {
    variables = { AGENT_RUNTIME_ARN = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn }
  }
  tracing_config { mode = "Active" }
}

resource "aws_iam_role" "scheduler" {
  name = "buy-sell-agent-${var.env}-scheduler"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "scheduler.amazonaws.com" } }]
  })
}

resource "aws_iam_role_policy" "scheduler" {
  role   = aws_iam_role.scheduler.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Action = "lambda:InvokeFunction", Resource = aws_lambda_function.scan.arn }] })
}

resource "aws_scheduler_schedule" "scan" {
  name                         = "buy-sell-agent-${var.env}-scan"
  schedule_expression          = var.scan_schedule
  schedule_expression_timezone = var.scan_timezone
  flexible_time_window { mode = "OFF" }
  target {
    arn      = aws_lambda_function.scan.arn
    role_arn = aws_iam_role.scheduler.arn
    retry_policy { maximum_retry_attempts = 2 }
  }
}

variable "scan_schedule" {
  description = "Frecuencia del escaneo (temporada de resultados: cada 30 minutos en horario de mercado)"
  type        = string
  default     = "cron(0/30 7-20 ? * MON-FRI *)"
}

variable "scan_timezone" {
  type    = string
  default = "America/New_York"
}
