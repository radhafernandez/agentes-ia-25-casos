# Red privada para el runtime del agente y la base. Sin internet: el runtime llega a Bedrock, ECR, CloudWatch,
# X-Ray y STS por VPC endpoints, y a S3 por gateway endpoint. Para usar una VPC existente defina vpc_id y subnet_ids
# (esa VPC debe tener salida a esos servicios por NAT o endpoints).

# AgentCore en modo VPC solo admite ciertas zonas, identificadas por ID (us-east-1: use1-az1, use1-az2, use1-az4)
data "aws_availability_zones" "agentcore" {
  state = "available"
  filter {
    name   = "zone-id"
    values = var.zone_ids
  }
}

locals {
  create_vpc = var.vpc_id == ""
  vpc_id     = local.create_vpc ? aws_vpc.this[0].id : var.vpc_id
  subnet_ids = local.create_vpc ? aws_subnet.private[*].id : var.subnet_ids
  azs        = slice(data.aws_availability_zones.agentcore.names, 0, min(2, length(data.aws_availability_zones.agentcore.names)))
  endpoints  = ["bedrock-runtime", "logs", "monitoring", "xray", "ecr.api", "ecr.dkr", "sts"]
}

resource "aws_vpc" "this" {
  count                = local.create_vpc ? 1 : 0
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = "database-assistant-${var.env}" }
}

resource "aws_default_security_group" "default" {
  count  = local.create_vpc ? 1 : 0
  vpc_id = aws_vpc.this[0].id
}

resource "aws_subnet" "private" {
  count             = local.create_vpc ? length(local.azs) : 0
  vpc_id            = aws_vpc.this[0].id
  cidr_block        = cidrsubnet(var.vpc_cidr, 4, count.index)
  availability_zone = local.azs[count.index]
  tags              = { Name = "database-assistant-${var.env}-private-${count.index}" }
}

resource "aws_route_table" "private" {
  count  = local.create_vpc ? 1 : 0
  vpc_id = aws_vpc.this[0].id
}

resource "aws_route_table_association" "private" {
  count          = local.create_vpc ? length(local.azs) : 0
  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private[0].id
}

resource "aws_security_group" "agent" {
  # checkov:skip=CKV2_AWS_5: se asocia al runtime de AgentCore (network_mode_config), recurso que checkov no reconoce
  name        = "database-assistant-${var.env}-agent"
  description = "Runtime del agente: solo salida a la base y a los endpoints"
  vpc_id      = local.vpc_id
}

resource "aws_security_group" "endpoints" {
  count       = local.create_vpc ? 1 : 0
  name        = "database-assistant-${var.env}-endpoints"
  description = "VPC endpoints de interfaz"
  vpc_id      = local.vpc_id
}

resource "aws_vpc_security_group_egress_rule" "agent_https" {
  security_group_id = aws_security_group.agent.id
  description       = "HTTPS a VPC endpoints y S3"
  cidr_ipv4         = local.create_vpc ? var.vpc_cidr : "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_vpc_security_group_egress_rule" "agent_s3" {
  count             = local.create_vpc ? 1 : 0
  security_group_id = aws_security_group.agent.id
  description       = "HTTPS a S3 por gateway endpoint"
  prefix_list_id    = aws_vpc_endpoint.s3[0].prefix_list_id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_vpc_security_group_egress_rule" "agent_db" {
  security_group_id            = aws_security_group.agent.id
  description                  = "PostgreSQL"
  referenced_security_group_id = var.create_database ? aws_security_group.db[0].id : null
  cidr_ipv4                    = var.create_database ? null : var.existing_db_cidr
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

resource "aws_vpc_security_group_ingress_rule" "endpoints" {
  count                        = local.create_vpc ? 1 : 0
  security_group_id            = aws_security_group.endpoints[0].id
  description                  = "HTTPS desde el runtime del agente"
  referenced_security_group_id = aws_security_group.agent.id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

resource "aws_vpc_endpoint" "interface" {
  for_each            = local.create_vpc ? toset(local.endpoints) : toset([])
  vpc_id              = local.vpc_id
  service_name        = "com.amazonaws.${var.region}.${each.value}"
  vpc_endpoint_type   = "Interface"
  subnet_ids          = local.subnet_ids
  security_group_ids  = [aws_security_group.endpoints[0].id]
  private_dns_enabled = true
}

resource "aws_vpc_endpoint" "s3" {
  count             = local.create_vpc ? 1 : 0
  vpc_id            = local.vpc_id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.private[0].id]
}

# Registros de flujo de la VPC (auditoría de red)
resource "aws_cloudwatch_log_group" "flow" {
  count             = local.create_vpc ? 1 : 0
  name              = "/vpc/database-assistant-${var.env}"
  retention_in_days = 365
  kms_key_id        = module.base.kms_key_arn
}

data "aws_iam_policy_document" "flow_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["vpc-flow-logs.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "flow" {
  count = local.create_vpc ? 1 : 0
  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"]
    resources = ["${aws_cloudwatch_log_group.flow[0].arn}:*"]
  }
}

resource "aws_iam_role" "flow" {
  count              = local.create_vpc ? 1 : 0
  name               = "database-assistant-${var.env}-flowlogs"
  assume_role_policy = data.aws_iam_policy_document.flow_assume.json
}

resource "aws_iam_role_policy" "flow" {
  count  = local.create_vpc ? 1 : 0
  name   = "flowlogs"
  role   = aws_iam_role.flow[0].id
  policy = data.aws_iam_policy_document.flow[0].json
}

resource "aws_flow_log" "this" {
  count           = local.create_vpc ? 1 : 0
  vpc_id          = aws_vpc.this[0].id
  traffic_type    = "ALL"
  log_destination = aws_cloudwatch_log_group.flow[0].arn
  iam_role_arn    = aws_iam_role.flow[0].arn
}
