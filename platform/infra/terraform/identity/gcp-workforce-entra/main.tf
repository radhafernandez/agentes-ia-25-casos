# Workforce Identity Federation con Microsoft Entra ID (OIDC): los usuarios de Entra entran a Google Cloud sin
# cuentas de Google y se autorizan por grupo en cada caso (variable invoker_members de access.tf).
# Se aplica una vez por organización. Crea la aplicación de Entra ID y el pool con su proveedor.
#
# Requisitos: rol roles/iam.workforcePoolAdmin en la organización y, en Entra ID, Application Administrator
# (o Cloud Application Administrator) para crear la aplicación y asignar grupos. Pasos: docs/identidad.md.
#
# Flujo ID_TOKEN: no hay secreto de cliente que guardar ni rotar. Los grupos llegan en el token como ids de objeto;
# con group_membership_claims = ApplicationGroup solo viajan los grupos asignados a la aplicación (evita el límite
# de 200 grupos por token).

terraform {
  required_version = ">= 1.7"
  required_providers {
    google  = { source = "hashicorp/google", version = ">= 7.0, < 9.0" }
    azuread = { source = "hashicorp/azuread", version = ">= 3.0, < 4.0" }
  }
  # backend "gcs" {
  #   bucket = "<bucket-de-estado-terraform>"
  #   prefix = "agentes/identity/gcp-workforce-entra"
  # }
}

provider "google" {}

provider "azuread" {
  tenant_id = var.entra_tenant_id
}

locals {
  callback = "https://auth.cloud.google/signin-callback/locations/global/workforcePools/${var.pool_id}/providers/${var.provider_id}"
  default  = "00000000-0000-0000-0000-000000000000" # acceso predeterminado de la aplicación (sin rol específico)
}

resource "azuread_application" "gcp" {
  display_name            = var.app_display_name
  sign_in_audience        = "AzureADMyOrg"
  group_membership_claims = ["ApplicationGroup"]

  web {
    redirect_uris = [local.callback]
    implicit_grant {
      id_token_issuance_enabled = true
    }
  }

  optional_claims {
    id_token {
      name = "groups"
    }
  }
}

resource "azuread_service_principal" "gcp" {
  client_id                    = azuread_application.gcp.client_id
  app_role_assignment_required = true # solo los grupos asignados pueden iniciar sesión
}

resource "azuread_app_role_assignment" "groups" {
  for_each            = toset(var.entra_group_object_ids)
  app_role_id         = local.default
  principal_object_id = each.value
  resource_object_id  = azuread_service_principal.gcp.object_id
}

resource "google_iam_workforce_pool" "entra" {
  workforce_pool_id = var.pool_id
  parent            = "organizations/${var.organization_id}"
  location          = "global"
  display_name      = "Microsoft Entra ID"
  description       = "Personal de la organización autenticado con Entra ID"
  session_duration  = var.session_duration
}

resource "google_iam_workforce_pool_provider" "entra" {
  workforce_pool_id   = google_iam_workforce_pool.entra.workforce_pool_id
  location            = "global"
  provider_id         = var.provider_id
  display_name        = "Entra ID (OIDC)"
  attribute_condition = "assertion.tid == '${var.entra_tenant_id}'"
  attribute_mapping = {
    "google.subject"      = "assertion.sub"
    "google.groups"       = "assertion.groups"
    "google.display_name" = "assertion.preferred_username"
    "attribute.oid"       = "assertion.oid"
  }
  oidc {
    issuer_uri = "https://login.microsoftonline.com/${var.entra_tenant_id}/v2.0"
    client_id  = azuread_application.gcp.client_id
    web_sso_config {
      response_type             = "ID_TOKEN"
      assertion_claims_behavior = "ONLY_ID_TOKEN_CLAIMS"
    }
  }
}
