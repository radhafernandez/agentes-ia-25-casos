// Caso 18 en Azure con Bicep: base común + Container Registry + OCR (Document Intelligence) + job diario de versiones.
// Despliegue:
//   az group create -n rg-protocol-summarizer-dev -l eastus2
//   az deployment group create -g rg-protocol-summarizer-dev -f main.bicep -p main.bicepparam

@allowed(['dev', 'staging', 'prod'])
param env string = 'dev'
param location string = resourceGroup().location
@description('Acceso de red público a Foundry, Key Vault, Storage y Container Registry. En prod use false con Private Endpoints (el registro pasa a SKU Premium).')
param publicNetworkAccess bool = true
@description('Implementaciones de modelos en Foundry; ver main.bicepparam')
param modelDeployments array
param imageTag string = 'v1'
@description('URL del servicio FHIR de la HCE para precalificar (vacío = deshabilitado). Asigne FHIR Data Reader a la identidad del agente con az role assignment create.')
param fhirBaseUrl string = ''

module base '../../../../platform/infra/bicep/agent-base.bicep' = {
  name: 'agent-base'
  params: {
    name: 'protocol-summarizer'
    env: env
    location: location
    modelDeployments: modelDeployments
    publicNetworkAccess: publicNetworkAccess
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  // checkov:skip=CKV_AZURE_163:el SKU es Standard o Premium según publicNetworkAccess (checkov no evalúa la condición); el escaneo de imágenes se activa con Defender for Containers
  name: 'acr${replace('protocol-summarizer-${env}', '-', '')}${take(uniqueString(resourceGroup().id), 6)}'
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

// OCR: Document Intelligence de la cuenta AIServices (nombre calculado igual que en agent-base.bicep)
resource foundryAccount 'Microsoft.CognitiveServices/accounts@2025-06-01' existing = {
  name: 'aif-protocol-summarizer-${env}'
  dependsOn: [base]
}

var cognitiveServicesUserRole = 'a97b65f3-24c7-4388-baec-2e87135dc908'

resource agentDocIntel 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: foundryAccount
  name: guid(foundryAccount.id, 'agent', cognitiveServicesUserRole)
  properties: {
    principalId: base.outputs.agentIdentityPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', cognitiveServicesUserRole)
  }
}

// ---------- versiones nuevas de protocolos (diario, 10:00 UTC) ----------
module versionsJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'versions-job'
  params: {
    name: 'protocol'
    env: env
    job: 'versions'
    location: location
    logAnalyticsWorkspaceName: 'log-protocol-summarizer-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/protocol-summarizer:${imageTag}'
    identityResourceId: resourceId('Microsoft.ManagedIdentity/userAssignedIdentities', 'id-protocol-summarizer-${env}')
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'protocol_agent', 'check_new_versions', '{}']
    cron: '0 10 * * *'
    environmentVariables: [
      { name: 'AGENT_CLOUD', value: 'azure' }
      { name: 'AZURE_CLIENT_ID', value: base.outputs.agentIdentityClientId }
      { name: 'FOUNDRY_PROJECT_ENDPOINT', value: base.outputs.foundryProjectEndpoint }
      { name: 'AGENT_MODEL_ID', value: 'principal' }
      { name: 'AGENT_FAST_MODEL_ID', value: 'rapido' }
      { name: 'AZURE_STORAGE_ACCOUNT_URL', value: base.outputs.storageAccountUrl }
      { name: 'AGENT_CONTAINER', value: base.outputs.storageContainer }
      { name: 'AGENT_OCR', value: 'docintel' }
      { name: 'DOCINTEL_ENDPOINT', value: foundryAccount.properties.endpoint }
      { name: 'FHIR_SOURCE', value: empty(fhirBaseUrl) ? 'disabled' : 'azure' }
      { name: 'FHIR_BASE_URL', value: fhirBaseUrl }
    ]
  }
}

output docIntelEndpoint string = foundryAccount.properties.endpoint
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
