// Caso 1 en Azure con Bicep: base común + Container Registry para la imagen del hosted agent.
// Despliegue:
//   az group create -n rg-investment-memo-dev -l eastus2
//   az deployment group create -g rg-investment-memo-dev -f main.bicep -p main.bicepparam

@allowed(['dev', 'staging', 'prod'])
param env string = 'dev'
param location string = resourceGroup().location
@description('Acceso de red público a Foundry, Key Vault, Storage y Container Registry. En prod use false con Private Endpoints (el registro pasa a SKU Premium).')
param publicNetworkAccess bool = true
@description('Implementaciones de modelos en Foundry; ver main.bicepparam')
param modelDeployments array

module base '../../../../platform/infra/bicep/agent-base.bicep' = {
  name: 'agent-base'
  params: {
    name: 'investment-memo'
    env: env
    location: location
    modelDeployments: modelDeployments
    publicNetworkAccess: publicNetworkAccess
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  // checkov:skip=CKV_AZURE_163:el SKU es Standard o Premium según publicNetworkAccess (checkov no evalúa la condición); el escaneo de imágenes se activa con Defender for Containers
  name: 'acr${replace('investment-memo-${env}', '-', '')}${take(uniqueString(resourceGroup().id), 6)}'
  location: location
  sku: { name: publicNetworkAccess ? 'Standard' : 'Premium' }
  properties: {
    adminUserEnabled: false
    publicNetworkAccess: publicNetworkAccess ? 'Enabled' : 'Disabled'
  }
}

var acrPullRole = '7f951dda-4ed3-4680-a7ca-43fe172d538d'

resource foundryAcrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: acr
  name: guid(acr.id, 'foundry', acrPullRole)
  properties: {
    principalId: base.outputs.foundryPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPullRole)
  }
}

output foundryProjectEndpoint string = base.outputs.foundryProjectEndpoint
output storageAccountUrl string = base.outputs.storageAccountUrl
output storageContainer string = base.outputs.storageContainer
output acrLoginServer string = acr.properties.loginServer
output keyVaultUri string = base.outputs.keyVaultUri

// Acceso de personas (docs/identidad.md): grupos de seguridad de Entra ID
@description('Grupos de Entra ID que pueden usar el agente (Azure AI User en Foundry)')
param invokerGroupObjectIds array = []
@description('Prefijos del contenedor que esos grupos pueden leer; vacío: solo usar el agente')
param invokerReadPrefixes array = []

module access '../../../../platform/infra/bicep/agent-access.bicep' = {
  name: 'agent-access'
  params: {
    foundryAccountName: base.outputs.foundryAccountName
    storageAccountName: base.outputs.storageAccountName
    containerName: base.outputs.storageContainer
    groupObjectIds: invokerGroupObjectIds
    readPrefixes: invokerReadPrefixes
  }
}
