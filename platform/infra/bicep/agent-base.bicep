// Módulo Bicep común para los 25 casos en Azure.
// Equivale a platform/infra/terraform/modules/azure-agent-base.
// Se despliega a nivel de grupo de recursos: az deployment group create ...

@description('Nombre corto del caso, ej. investment-memo')
@minLength(3)
@maxLength(20)
param name string

@allowed(['dev', 'staging', 'prod'])
param env string

param location string = resourceGroup().location

@description('Implementaciones de modelos: [{ name, format, model, version, sku, capacity }]. Consulte el catálogo de Foundry antes de desplegar.')
param modelDeployments array = []

@description('En prod use false junto con Private Endpoints')
param publicNetworkAccess bool = true

param logRetentionDays int = 90

var prefix = '${name}-${env}'
// Key Vault, Storage, el subdominio de Foundry y el ACR de cada caso tienen nombres globales: el sufijo (determinista
// por grupo de recursos) evita choques entre lectores de la guía y entre dev, staging y prod.
var suffix = take(uniqueString(resourceGroup().id), 6)
var compact = '${take(replace(name, '-', ''), 14)}${take(env, 1)}${suffix}'
var tags = {
  project: name
  env: env
  managed_by: 'bicep'
}

// IDs de roles integrados
var roleBlobContributor = 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'
var roleKvSecretsUser = '4633458b-17de-408a-b874-0445c86b69e6'
var roleOpenAIUser = '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
var roleAzureAIUser = '53ca6127-db72-4b80-b1b0-d745d6d5456d'

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-${prefix}'
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: logRetentionDays
  }
}

resource appi 'Microsoft.Insights/components@2020-02-02' = {
  name: 'appi-${prefix}'
  location: location
  kind: 'other'
  tags: tags
  properties: {
    Application_Type: 'other'
    WorkspaceResourceId: logs.id
  }
}

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-${prefix}'
  location: location
  tags: tags
}

resource kv 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: 'kv${compact}'
  location: location
  tags: tags
  properties: {
    tenantId: subscription().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 30
    enablePurgeProtection: env == 'prod' ? true : null
    publicNetworkAccess: publicNetworkAccess ? 'Enabled' : 'Disabled'
  }
}

resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: 'st${compact}'
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: { name: env == 'prod' ? 'Standard_ZRS' : 'Standard_LRS' }
  properties: {
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    supportsHttpsTrafficOnly: true
    publicNetworkAccess: publicNetworkAccess ? 'Enabled' : 'Disabled'
    networkAcls: {
      defaultAction: publicNetworkAccess ? 'Allow' : 'Deny'
      bypass: 'AzureServices'
    }
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: storage
  name: 'default'
  properties: {
    isVersioningEnabled: true
    deleteRetentionPolicy: { enabled: true, days: 30 }
  }
}

resource container 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'agent-data'
  properties: { publicAccess: 'None' }
}

resource foundry 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: 'aif-${prefix}'
  location: location
  tags: tags
  kind: 'AIServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  properties: {
    customSubDomainName: 'aif-${prefix}-${suffix}'
    allowProjectManagement: true
    disableLocalAuth: true
    publicNetworkAccess: publicNetworkAccess ? 'Enabled' : 'Disabled'
  }
}

resource project 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' = {
  parent: foundry
  name: 'proj-${prefix}'
  location: location
  tags: tags
  identity: { type: 'SystemAssigned' }
  properties: {
    displayName: 'Agente ${prefix}'
    description: 'Proyecto de Foundry del caso ${name}'
  }
}

@batchSize(1)
resource deployments 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = [for d in modelDeployments: {
  parent: foundry
  name: d.name
  sku: { name: d.?sku ?? 'GlobalStandard', capacity: d.?capacity ?? 50 }
  properties: {
    model: { format: d.format, name: d.model, version: d.version }
  }
}]

resource raBlob 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: storage
  name: guid(storage.id, identity.id, roleBlobContributor)
  properties: {
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleBlobContributor)
  }
}

resource raKv 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: kv
  name: guid(kv.id, identity.id, roleKvSecretsUser)
  properties: {
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleKvSecretsUser)
  }
}

resource raOpenAI 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: foundry
  name: guid(foundry.id, identity.id, roleOpenAIUser)
  properties: {
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleOpenAIUser)
  }
}

resource raAIUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: foundry
  name: guid(foundry.id, identity.id, roleAzureAIUser)
  properties: {
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleAzureAIUser)
  }
}

resource diag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: foundry
  name: 'diag-${prefix}'
  properties: {
    workspaceId: logs.id
    logs: [{ categoryGroup: 'allLogs', enabled: true }]
    metrics: [{ category: 'AllMetrics', enabled: true }]
  }
}

output foundryProjectEndpoint string = 'https://${foundry.properties.customSubDomainName}.services.ai.azure.com/api/projects/${project.name}'
output foundryAccountName string = foundry.name
output foundryPrincipalId string = foundry.identity.principalId
output storageAccountUrl string = storage.properties.primaryEndpoints.blob
output storageContainer string = container.name
output storageAccountName string = storage.name
output agentIdentityId string = identity.id
output agentIdentityClientId string = identity.properties.clientId
output agentIdentityPrincipalId string = identity.properties.principalId
output keyVaultUri string = kv.properties.vaultUri
output appInsightsConnectionString string = appi.properties.ConnectionString
output logAnalyticsWorkspaceId string = logs.id
output nameSuffix string = suffix
