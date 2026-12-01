// Key Vault editorial: credenciales que solo usan personas (WordPress en los casos 21 y 23). Separado del Key Vault del
// agente, cuya identidad lee todos sus secretos: aquí el agente no tiene rol.
// Valor del secreto: az keyvault secret set --vault-name <vaultName> -n wp-credentials --file <archivo>   (contenido: <json>)

param name string
@allowed(['dev', 'staging', 'prod'])
param env string
param location string = resourceGroup().location
@description('Grupos de Entra ID que leen los secretos (editores)')
param readerGroupObjectIds array = []
@description('Quienes cargan y rotan los secretos')
param secretOfficerObjectIds array = []
@description('Identidades administradas que leen los secretos (p. ej. el gateway del caso 25)')
param readerServicePrincipalIds array = []
@description('Rangos públicos permitidos; vacío: sin restricción de red (solo Entra ID)')
param allowedIpRanges array = []

var readerRoleId = '4633458b-17de-408a-b874-0445c86b69e6'
var officerRoleId = 'b86a8fe4-44ce-4948-aee5-eccb2c155cd7'

resource kv 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: '${take('kved${replace(name, '-', '')}', 14)}${take(env, 4)}${take(uniqueString(subscription().id), 6)}'
  location: location
  properties: {
    tenantId: subscription().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 30
    enablePurgeProtection: env == 'prod' ? true : null
    publicNetworkAccess: 'Enabled'
    networkAcls: {
      defaultAction: empty(allowedIpRanges) ? 'Allow' : 'Deny'
      bypass: 'None'
      ipRules: [for ip in allowedIpRanges: { value: ip }]
    }
  }
}

resource reader 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for g in readerGroupObjectIds: {
  scope: kv
  name: guid(kv.id, g, readerRoleId)
  properties: {
    principalId: g
    principalType: 'Group'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', readerRoleId)
  }
}]

resource spReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for sp in readerServicePrincipalIds: {
  scope: kv
  name: guid(kv.id, sp, readerRoleId)
  properties: {
    principalId: sp
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', readerRoleId)
  }
}]

resource officer 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for p in secretOfficerObjectIds: {
  scope: kv
  name: guid(kv.id, p, officerRoleId)
  properties: {
    principalId: p
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', officerRoleId)
  }
}]

output vaultName string = kv.name
output vaultUri string = kv.properties.vaultUri
