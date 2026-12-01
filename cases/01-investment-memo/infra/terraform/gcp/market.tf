# Token del proveedor de datos de mercado (servidor MCP). El secreto se crea sin versión para que no quede en el estado:
#   gcloud secrets versions add investment-memo-<env>-market-mcp-token --data-file=token.txt
# El agente lo lee con su cuenta de servicio (agentkit.secrets, MARKET_MCP_TOKEN_SECRET_ID).
variable "market_mcp_url" {
  description = "URL del servidor MCP del proveedor de datos de mercado (opcional)"
  type        = string
  default     = ""
}

# El agente de servicio de Secret Manager cifra con la llave del caso (CMEK)
resource "google_project_service_identity" "secretmanager" {
  count    = var.market_mcp_url == "" ? 0 : 1
  provider = google-beta
  service  = "secretmanager.googleapis.com"
}

resource "google_kms_crypto_key_iam_member" "secretmanager" {
  count         = var.market_mcp_url == "" ? 0 : 1
  crypto_key_id = module.base.kms_key_id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:${google_project_service_identity.secretmanager[0].email}"
}

resource "google_secret_manager_secret" "market" {
  count     = var.market_mcp_url == "" ? 0 : 1
  secret_id = "investment-memo-${var.env}-market-mcp-token"
  replication {
    user_managed {
      replicas {
        location = var.region
        customer_managed_encryption {
          kms_key_name = module.base.kms_key_id
        }
      }
    }
  }
  depends_on = [google_kms_crypto_key_iam_member.secretmanager]
}

resource "google_secret_manager_secret_iam_member" "market" {
  count     = var.market_mcp_url == "" ? 0 : 1
  secret_id = google_secret_manager_secret.market[0].id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${module.base.agent_service_account}"
}

output "market_secret_id" { value = one(google_secret_manager_secret.market[*].secret_id) }
