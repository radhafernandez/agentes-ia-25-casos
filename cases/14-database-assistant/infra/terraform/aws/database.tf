# Aurora PostgreSQL Serverless v2 con autenticación IAM (el agente no usa contraseñas), Data API para la carga
# inicial sin bastión, cifrado con la llave del caso, Performance Insights y pg_stat_statements.
# Para una base existente: create_database = false y db_host / db_resource_id / existing_db_cidr.

data "aws_caller_identity" "current" {}

resource "aws_db_subnet_group" "db" {
  count      = var.create_database ? 1 : 0
  name       = "database-assistant-${var.env}"
  subnet_ids = local.subnet_ids
}

resource "aws_security_group" "db" {
  count       = var.create_database ? 1 : 0
  name        = "database-assistant-${var.env}-db"
  description = "Aurora PostgreSQL: solo desde el runtime del agente"
  vpc_id      = local.vpc_id
}

resource "aws_vpc_security_group_ingress_rule" "db_from_agent" {
  count                        = var.create_database ? 1 : 0
  security_group_id            = aws_security_group.db[0].id
  description                  = "PostgreSQL desde el agente"
  referenced_security_group_id = aws_security_group.agent.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

resource "aws_rds_cluster_parameter_group" "db" {
  count  = var.create_database ? 1 : 0
  name   = "database-assistant-${var.env}"
  family = "aurora-postgresql16"

  parameter {
    name  = "log_min_duration_statement"
    value = "1000"
  }
  parameter {
    name  = "log_statement"
    value = "ddl"
  }
  parameter {
    name  = "pg_stat_statements.track"
    value = "top"
  }
  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }
}

resource "aws_rds_cluster" "db" {
  # checkov:skip=CKV2_AWS_8: respaldos automáticos de Aurora (14 días) y snapshot final; agregue un plan de AWS Backup si su política lo exige
  count                               = var.create_database ? 1 : 0
  cluster_identifier                  = "database-assistant-${var.env}"
  engine                              = "aurora-postgresql"
  engine_version                      = var.db_engine_version
  database_name                       = var.db_name
  master_username                     = "dbadmin"
  manage_master_user_password         = true
  master_user_secret_kms_key_id       = module.base.kms_key_arn
  iam_database_authentication_enabled = true
  enable_http_endpoint                = true
  storage_encrypted                   = true
  kms_key_id                          = module.base.kms_key_arn
  db_subnet_group_name                = aws_db_subnet_group.db[0].name
  vpc_security_group_ids              = [aws_security_group.db[0].id]
  db_cluster_parameter_group_name     = aws_rds_cluster_parameter_group.db[0].name
  backup_retention_period             = 14
  preferred_backup_window             = "07:00-08:00"
  copy_tags_to_snapshot               = true
  deletion_protection                 = var.deletion_protection
  skip_final_snapshot                 = false
  final_snapshot_identifier           = "database-assistant-${var.env}-final"
  enabled_cloudwatch_logs_exports     = ["postgresql"]

  serverlessv2_scaling_configuration {
    min_capacity = var.db_min_acu
    max_capacity = var.db_max_acu
  }
}

data "aws_iam_policy_document" "monitoring_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["monitoring.rds.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "monitoring" {
  count              = var.create_database ? 1 : 0
  name               = "database-assistant-${var.env}-rds-monitoring"
  assume_role_policy = data.aws_iam_policy_document.monitoring_assume.json
}

resource "aws_iam_role_policy_attachment" "monitoring" {
  count      = var.create_database ? 1 : 0
  role       = aws_iam_role.monitoring[0].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonRDSEnhancedMonitoringRole"
}

resource "aws_rds_cluster_instance" "db" {
  count                                 = var.create_database ? 1 : 0
  identifier                            = "database-assistant-${var.env}-1"
  cluster_identifier                    = aws_rds_cluster.db[0].id
  instance_class                        = "db.serverless"
  engine                                = aws_rds_cluster.db[0].engine
  engine_version                        = aws_rds_cluster.db[0].engine_version
  db_subnet_group_name                  = aws_db_subnet_group.db[0].name
  publicly_accessible                   = false
  auto_minor_version_upgrade            = true
  performance_insights_enabled          = true
  performance_insights_kms_key_id       = module.base.kms_key_arn
  performance_insights_retention_period = 7
  monitoring_interval                   = 60
  monitoring_role_arn                   = aws_iam_role.monitoring[0].arn
}

locals {
  db_host        = var.create_database ? aws_rds_cluster.db[0].reader_endpoint : var.db_host
  db_resource_id = var.create_database ? aws_rds_cluster.db[0].cluster_resource_id : var.db_resource_id
}

# El rol del runtime solo puede conectarse como el usuario de solo lectura del agente
data "aws_iam_policy_document" "db_connect" {
  statement {
    sid       = "RdsIamConnect"
    actions   = ["rds-db:connect"]
    resources = ["arn:aws:rds-db:${var.region}:${data.aws_caller_identity.current.account_id}:dbuser:${local.db_resource_id}/${var.db_user}"]
  }
}

resource "aws_iam_role_policy" "db_connect" {
  name   = "rds-iam-connect"
  role   = module.base.runtime_role_name
  policy = data.aws_iam_policy_document.db_connect.json
}
