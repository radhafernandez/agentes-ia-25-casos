// Acceso de personas a un agente en Azure (docs/identidad.md). Azure usa Microsoft Entra ID de forma nativa:
// se asignan grupos de seguridad, no usuarios sueltos.
//   - Azure AI User en el recurso de Foundry: usar el agente desde el portal de Foundry, el SDK o la API.
//   - Storage Blob Data Reader en el contenedor, con condición ABAC por prefijo: descargar solo las salidas.
//   - Opcional: Storage Blob Data Contributor limitado por prefijo para un grupo con escritura (ej. dueños del modelo).

@description('Nombre del recurso de Foundry (salida foundryAccountName de agent-base.bicep)')
param foundryAccountName string
@description('Nombre de la cuenta de almacenamiento (salida storageAccountName)')
param storageAccountName string
@description('Contenedor de datos del agente (salida storageContainer)')
param containerName string
@description('Ids de objeto de los grupos de Entra ID')
param groupObjectIds array = []
@description('Prefijos de blob que esos grupos pueden leer; vacío: sin acceso al almacenamiento')
param readPrefixes array = []
@description('Grupos con lectura y escritura limitadas a writePrefixes (ej. dueños de un modelo)')
param writerGroupObjectIds array = []
@description('Prefijos de blob con escritura para writerGroupObjectIds')
param writePrefixes array = []

var roleAzureAIUser = '53ca6127-db72-4b80-b1b0-d745d6d5456d'
var roleBlobReader = '2a2b9908-6ea1-4ae2-8e65-a410df84e7d1'
var roleBlobContributor = 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'
var writePaths = [for p in writePrefixes: '@Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith \'${p}\'']
var blobActions = ['write', 'add/action', 'delete']
// Leer un blob (sin listar) se limita por ruta; listar (Blob.List) por el prefijo de la solicitud
var readNoList = '!(ActionMatches{\'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read\'} AND NOT SubOperationMatches{\'Blob.List\'})'
var listOnly = '!(ActionMatches{\'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read\'} AND SubOperationMatches{\'Blob.List\'})'
var writeNotActions = [for a in blobActions: '!(ActionMatches{\'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/${a}\'})']
var notActions = concat([readNoList], writeNotActions)
var writeListPrefixes = [for p in writePrefixes: '@Request[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:prefix] StringStartsWith \'${p}\'']
var readListPrefixes = [for p in readPrefixes: '@Request[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:prefix] StringStartsWith \'${p}\'']
var writeCondition = '((${join(notActions, ' AND ')}) OR (${join(writePaths, ' OR ')})) AND ((${listOnly}) OR (${join(writeListPrefixes, ' OR ')}))'
var pathConditions = [for p in readPrefixes: '@Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith \'${p}\'']
var readCondition = '((${readNoList}) OR (${join(pathConditions, ' OR ')})) AND ((${listOnly}) OR (${join(readListPrefixes, ' OR ')}))'

resource foundry 'Microsoft.CognitiveServices/accounts@2025-06-01' existing = {
  name: foundryAccountName
}

resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' existing = {
  name: storageAccountName
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' existing = {
  parent: storage
  name: 'default'
}

resource container 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' existing = {
  parent: blobService
  name: containerName
}

resource aiUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for g in groupObjectIds: {
  scope: foundry
  name: guid(foundry.id, g, roleAzureAIUser)
  properties: {
    principalId: g
    principalType: 'Group'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleAzureAIUser)
  }
}]

resource blobReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for g in (empty(readPrefixes) ? [] : groupObjectIds): {
  scope: container
  name: guid(container.id, g, roleBlobReader)
  properties: {
    principalId: g
    principalType: 'Group'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleBlobReader)
    conditionVersion: '2.0'
    condition: readCondition
  }
}]

resource blobWriter 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for g in (empty(writePrefixes) ? [] : writerGroupObjectIds): {
  scope: container
  name: guid(container.id, g, roleBlobContributor)
  properties: {
    principalId: g
    principalType: 'Group'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleBlobContributor)
    conditionVersion: '2.0'
    condition: writeCondition
  }
}]
