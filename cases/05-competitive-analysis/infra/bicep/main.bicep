// Caso 5 en Azure con Bicep: base común + Container Registry para la imagen del hosted agent.
// Despliegue:
//   az group create -n rg-competitive-analysis-dev -l eastus2
//   az deployment group create -g rg-competitive-analysis-dev -f main.bicep -p main.bicepparam

@allowed(['dev', 'staging', 'prod'])
param env string = 'dev'
param location string = resourceGroup().location
@description('Acceso de red público a Foundry, Key Vault, Storage y Container Registry. En prod use false con Private Endpoints (el registro pasa a SKU Premium).')
param publicNetworkAccess bool = true
@description('Implementaciones de modelos en Foundry; ver main.bicepparam')
param modelDeployments array
@description('Nombre del bot y correo de contacto para las páginas vigiladas')
param crawlerUserAgent string
@description('Empresa y correo de contacto exigidos por la SEC')
param secUserAgent string
param webSource string = 'http'
param edgarSource string = 'sec'
param imageTag string = 'v1'

module base '../../../../platform/infra/bicep/agent-base.bicep' = {
  name: 'agent-base'
  params: {
    name: 'competitive-analysis'
    env: env
    location: location
    modelDeployments: modelDeployments
    publicNetworkAccess: publicNetworkAccess
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  // checkov:skip=CKV_AZURE_163:el SKU es Standard o Premium según publicNetworkAccess (checkov no evalúa la condición); el escaneo de imágenes se activa con Defender for Containers
  name: 'acr${replace('competitive-analysis-${env}', '-', '')}${take(uniqueString(resourceGroup().id), 6)}'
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

var jobEnv = [
  { name: 'AGENT_CLOUD', value: 'azure' }
  { name: 'AZURE_CLIENT_ID', value: base.outputs.agentIdentityClientId }
  { name: 'FOUNDRY_PROJECT_ENDPOINT', value: base.outputs.foundryProjectEndpoint }
  { name: 'AGENT_MODEL_ID', value: 'principal' }
  { name: 'AGENT_FAST_MODEL_ID', value: 'rapido' }
  { name: 'AZURE_STORAGE_ACCOUNT_URL', value: base.outputs.storageAccountUrl }
  { name: 'AGENT_CONTAINER', value: base.outputs.storageContainer }
  { name: 'CRAWLER_USER_AGENT', value: crawlerUserAgent }
  { name: 'SEC_USER_AGENT', value: secUserAgent }
  { name: 'WEB_SOURCE', value: webSource }
  { name: 'EDGAR_SOURCE', value: edgarSource }
]
var identityId = resourceId('Microsoft.ManagedIdentity/userAssignedIdentities', 'id-competitive-analysis-${env}')

module scanJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'scan-job'
  params: {
    name: 'compet'
    env: env
    job: 'scan'
    location: location
    logAnalyticsWorkspaceName: 'log-competitive-analysis-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/competitive-analysis:${imageTag}'
    identityResourceId: identityId
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'competitive_agent', 'scan']
    cron: '0 10 * * *'
    environmentVariables: jobEnv
  }
}

module digestJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'digest-job'
  params: {
    name: 'compet'
    env: env
    job: 'digest'
    location: location
    logAnalyticsWorkspaceName: 'log-competitive-analysis-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/competitive-analysis:${imageTag}'
    identityResourceId: identityId
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'competitive_agent', 'digest', '{"days": 7}']
    cron: '30 11 * * 1'
    environmentVariables: jobEnv
    environmentId: scanJob.outputs.environmentId
    createAcrPull: false
  }
}

output foundryProjectEndpoint string = base.outputs.foundryProjectEndpoint
output storageAccountUrl string = base.outputs.storageAccountUrl
output storageContainer string = base.outputs.storageContainer
output acrLoginServer string = acr.properties.loginServer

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
