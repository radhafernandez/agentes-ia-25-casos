output "permission_set_arns" { value = { for k, p in aws_ssoadmin_permission_set.this : k => p.arn } }
output "identity_store_id" { value = local.identity_store_id }
output "groups" { value = { for k, g in data.aws_identitystore_group.this : k => g.group_id } }
