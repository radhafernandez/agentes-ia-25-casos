# IAM Identity Center con Microsoft Entra ID como fuente de identidad: conjuntos de permisos y asignaciones por grupo.
# Se aplica una vez por organización, en la cuenta de administración o en la cuenta delegada de Identity Center.
#
# Antes de aplicar (consola, una sola vez; pasos en docs/identidad.md, sección AWS):
#   1. Identity Center > Settings > Identity source: External identity provider con la aplicación empresarial
#      "AWS IAM Identity Center" de Entra ID (SAML).
#   2. Aprovisionamiento automático (SCIM) desde Entra ID con los grupos asignados a esa aplicación.
#   3. Espere a que los grupos aparezcan en Identity Center > Groups (el ciclo de SCIM tarda hasta 40 minutos).
# Cada caso crea en su cuenta la política <caso>-<ambiente>-invoke (salida invoke_policy_name); el conjunto de
# permisos la referencia por nombre, así que debe existir en cada cuenta asignada antes de aprovisionar.

terraform {
  required_version = ">= 1.7"
  required_providers {
    aws = { source = "hashicorp/aws", version = ">= 6.18, < 7.0" }
  }
  # backend "s3" {
  #   bucket       = "<bucket-de-estado-terraform>"
  #   key          = "agentes/identity/aws-identity-center.tfstate"
  #   region       = "us-east-1"
  #   use_lockfile = true
  #   encrypt      = true
  # }
}

provider "aws" {
  region = var.region
  default_tags { tags = { component = "agentes-ia-identity" } }
}

data "aws_ssoadmin_instances" "this" {}

locals {
  instance_arn      = one(data.aws_ssoadmin_instances.this.arns)
  identity_store_id = one(data.aws_ssoadmin_instances.this.identity_store_ids)
  policy_pairs = merge([for k, a in var.assignments : {
    for p in a.policy_names : "${k}/${p}" => { key = k, policy = p }
  }]...)
  account_pairs = merge([for k, a in var.assignments : {
    for acct in a.account_ids : "${k}/${acct}" => { key = k, account = acct }
  }]...)
}

# Grupo de Entra ID sincronizado por SCIM (se busca por nombre para mostrar)
data "aws_identitystore_group" "this" {
  for_each          = var.assignments
  identity_store_id = local.identity_store_id
  alternate_identifier {
    unique_attribute {
      attribute_path  = "DisplayName"
      attribute_value = each.value.group_display_name
    }
  }
}

resource "aws_ssoadmin_permission_set" "this" {
  for_each         = var.assignments
  name             = each.key
  description      = each.value.description
  instance_arn     = local.instance_arn
  session_duration = each.value.session_duration
}

resource "aws_ssoadmin_customer_managed_policy_attachment" "this" {
  for_each           = local.policy_pairs
  instance_arn       = local.instance_arn
  permission_set_arn = aws_ssoadmin_permission_set.this[each.value.key].arn
  customer_managed_policy_reference {
    name = each.value.policy
    path = "/"
  }
}

resource "aws_ssoadmin_account_assignment" "this" {
  for_each           = local.account_pairs
  instance_arn       = local.instance_arn
  permission_set_arn = aws_ssoadmin_permission_set.this[each.value.key].arn
  principal_type     = "GROUP"
  principal_id       = data.aws_identitystore_group.this[each.value.key].group_id
  target_type        = "AWS_ACCOUNT"
  target_id          = each.value.account
  depends_on         = [aws_ssoadmin_customer_managed_policy_attachment.this]
}
