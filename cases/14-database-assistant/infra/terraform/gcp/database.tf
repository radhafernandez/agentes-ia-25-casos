# Cloud SQL para PostgreSQL 18 con CMEK, autenticación IAM para la cuenta de servicio del agente (sin contraseña),
# respaldos con PITR, Query Insights y pg_stat_statements. El agente se conecta con Cloud SQL Python Connector
# (túnel mTLS autorizado por IAM): IP pública sin redes autorizadas y certificado de cliente obligatorio.
# Para una base existente: create_database = false, db_instance_connection_name y cree el usuario IAM del agente.

resource "google_project_service_identity" "sql" {
  provider = google-beta
  project  = var.project_id
  service  = "sqladmin.googleapis.com"
}

resource "google_kms_crypto_key_iam_member" "sql" {
  count         = var.create_database ? 1 : 0
  crypto_key_id = module.base.kms_key_id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:${google_project_service_identity.sql.email}"
}

resource "google_sql_database_instance" "db" {
  # checkov:skip=CKV_GCP_60: IP pública sin redes autorizadas; solo acepta Cloud SQL Connector con certificado de cliente e IAM. Use private_network con PSC-I para cerrar la IP
  count               = var.create_database ? 1 : 0
  name                = "database-assistant-${var.env}"
  database_version    = "POSTGRES_18"
  region              = var.region
  encryption_key_name = module.base.kms_key_id
  deletion_protection = var.deletion_protection
  depends_on          = [google_kms_crypto_key_iam_member.sql]

  settings {
    tier                        = var.db_tier
    edition                     = "ENTERPRISE"
    availability_type           = var.env == "prod" ? "REGIONAL" : "ZONAL"
    disk_autoresize             = true
    deletion_protection_enabled = var.deletion_protection
    user_labels                 = { case = "14-database-assistant", env = var.env }

    ip_configuration {
      ipv4_enabled = true
      ssl_mode     = "TRUSTED_CLIENT_CERTIFICATE_REQUIRED"
    }

    backup_configuration {
      enabled                        = true
      point_in_time_recovery_enabled = true
      start_time                     = "07:00"
      backup_retention_settings {
        retained_backups = 14
      }
    }

    insights_config {
      query_insights_enabled  = true
      record_application_tags = true
      record_client_address   = false
    }

    maintenance_window {
      day  = 7
      hour = 8
    }

    database_flags {
      name  = "cloudsql.iam_authentication"
      value = "on"
    }
    database_flags {
      name  = "cloudsql.enable_pgaudit"
      value = "on"
    }
    database_flags {
      name  = "pgaudit.log"
      value = "ddl,role"
    }
    database_flags {
      name  = "log_checkpoints"
      value = "on"
    }
    database_flags {
      name  = "log_connections"
      value = "on"
    }
    database_flags {
      name  = "log_disconnections"
      value = "on"
    }
    database_flags {
      name  = "log_lock_waits"
      value = "on"
    }
    database_flags {
      name  = "log_hostname"
      value = "on"
    }
    database_flags {
      name  = "log_duration"
      value = "on"
    }
    database_flags {
      name  = "log_temp_files"
      value = "0"
    }
    database_flags {
      name  = "log_error_verbosity"
      value = "default"
    }
    database_flags {
      name  = "log_min_messages"
      value = "error"
    }
    database_flags {
      name  = "log_min_error_statement"
      value = "error"
    }
    database_flags {
      name  = "log_min_duration_statement"
      value = "-1"
    }
    database_flags {
      name  = "log_statement"
      value = "ddl"
    }
    database_flags {
      name  = "pg_stat_statements.track"
      value = "top"
    }
  }
}

resource "google_sql_database" "db" {
  count    = var.create_database ? 1 : 0
  name     = var.db_name
  instance = google_sql_database_instance.db[0].name
}

# Usuario IAM del agente: nombre = correo de la cuenta de servicio sin ".gserviceaccount.com"
resource "google_sql_user" "agent" {
  count    = var.create_database ? 1 : 0
  name     = local.db_user
  instance = google_sql_database_instance.db[0].name
  type     = "CLOUD_IAM_SERVICE_ACCOUNT"
}

# Usuario administrador para la carga inicial y los GRANT (scripts/seed.py). La contraseña queda en Secret Manager;
# el estado de Terraform la contiene: use backend GCS cifrado con acceso restringido.
resource "random_password" "admin" {
  count   = var.create_database ? 1 : 0
  length  = 32
  special = false
}

resource "google_sql_user" "admin" {
  count    = var.create_database ? 1 : 0
  name     = "postgres"
  instance = google_sql_database_instance.db[0].name
  password = random_password.admin[0].result
}

resource "google_secret_manager_secret" "admin" {
  count     = var.create_database ? 1 : 0
  secret_id = "database-assistant-${var.env}-admin"
  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_version" "admin" {
  count       = var.create_database ? 1 : 0
  secret      = google_secret_manager_secret.admin[0].id
  secret_data = random_password.admin[0].result
}

locals {
  db_user     = trimsuffix(module.base.agent_service_account, ".gserviceaccount.com")
  db_instance = var.create_database ? google_sql_database_instance.db[0].connection_name : var.db_instance_connection_name
}
