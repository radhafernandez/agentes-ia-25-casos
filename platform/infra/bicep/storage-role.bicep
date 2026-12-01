// Rol sobre una cuenta de almacenamiento cuyo nombre se conoce al desplegar (salida de agent-base).
param storageAccountName string
param principalId string
@allowed(['ServicePrincipal', 'Group', 'User'])
param principalType string = 'ServicePrincipal'
param roleDefinitionId string
param purpose string

resource account 'Microsoft.Storage/storageAccounts@2023-05-01' existing = {
  name: storageAccountName
}

resource assignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: account
  name: guid(account.id, principalId, roleDefinitionId, purpose)
  properties: {
    principalId: principalId
    principalType: principalType
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleDefinitionId)
  }
}
