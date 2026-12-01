# Token del proveedor de datos de mercado (servidor MCP). El secreto se crea sin valor para que no quede en el estado:
#   aws secretsmanager put-secret-value --secret-id $(terraform output -raw market_secret_arn) --secret-string file://token.txt
# El runtime lo lee con su rol (agentkit.secrets, MARKET_MCP_TOKEN_SECRET_ID).
resource "aws_secretsmanager_secret" "market" {
  # checkov:skip=CKV2_AWS_57:Token emitido por el proveedor de datos; se rota en el proveedor y se actualiza con put-secret-value (runbook)
  count       = var.market_mcp_url == "" ? 0 : 1
  name        = "investment-memo/${var.env}/market-mcp-token"
  description = "Token del servidor MCP de datos de mercado"
  kms_key_id  = module.base.kms_key_arn
}

data "aws_iam_policy_document" "market" {
  count = var.market_mcp_url == "" ? 0 : 1
  statement {
    sid       = "ReadMarketToken"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [aws_secretsmanager_secret.market[0].arn]
  }
}

resource "aws_iam_role_policy" "market" {
  count  = var.market_mcp_url == "" ? 0 : 1
  name   = "market-mcp-token"
  role   = module.base.runtime_role_name
  policy = data.aws_iam_policy_document.market[0].json
}

output "market_secret_arn" { value = one(aws_secretsmanager_secret.market[*].arn) }
