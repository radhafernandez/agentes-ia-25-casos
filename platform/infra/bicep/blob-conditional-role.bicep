// Rol de datos de blob con condición ABAC sobre un contenedor, para grupos de Entra ID.
// Lo usan los casos cuyos roles de decisión (dueño editorial, dueño del modelo) necesitan leer un prefijo amplio y
// escribir solo en algunos: la condición la arma el caso (ver docs/identidad.md, sección Azure).

@description('Cuenta de almacenamiento de datos del agente')
param storageAccountName string
@description('Contenedor de datos del agente')
param containerName string
@description('Id de objeto de los grupos de Entra ID (o de identidades administradas con principalType ServicePrincipal)')
param groupObjectIds array
@description('Condición ABAC 2.0 (lectura por ruta, listado por prefijo de la solicitud, escritura por ruta)')
param condition string
@description('Sufijo para el nombre determinista de la asignación')
param purpose string
param roleDefinitionId string = 'ba92f5b4-2d11-453d-a403-e96b0029c9fe' // Storage Blob Data Contributor
@description('Group para personas; ServicePrincipal para la identidad de un gateway')
@allowed(['Group', 'ServicePrincipal'])
param principalType string = 'Group'

resource account 'Microsoft.Storage/storageAccounts@2023-05-01' existing = {
  name: storageAccountName
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' existing = {
  parent: account
  name: 'default'
}

resource container 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' existing = {
  parent: blobService
  name: containerName
}

resource assignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for g in groupObjectIds: {
  scope: container
  name: guid(container.id, g, purpose)
  properties: {
    principalId: g
    principalType: principalType
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleDefinitionId)
    conditionVersion: '2.0'
    condition: condition
  }
}]
