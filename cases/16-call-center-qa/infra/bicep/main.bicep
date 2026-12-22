// Caso 16 en Azure con Bicep: base común + Container Registry + Azure AI Speech + jobs nocturno y semanal.
// Despliegue:
//   az group create -n rg-call-center-qa-dev -l eastus2
//   az deployment group create -g rg-call-center-qa-dev -f main.bicep -p main.bicepparam

@allowed(['dev', 'staging', 'prod'])
param env string = 'dev'
param location string = resourceGroup().location
@description('Acceso de red público a Foundry, Key Vault, Storage y Container Registry. En prod use false con Private Endpoints (el registro pasa a SKU Premium).')
param publicNetworkAccess bool = true
@description('Implementaciones de modelos en Foundry; ver main.bicepparam')
param modelDeployments array
param imageTag string = 'v1'
param qaLanguage string = 'es-US'

module base '../../../../platform/infra/bicep/agent-base.bicep' = {
  name: 'agent-base'
  params: {
    name: 'call-center-qa'
    env: env
    location: location
    modelDeployments: modelDeployments
    publicNetworkAccess: publicNetworkAccess
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  // checkov:skip=CKV_AZURE_163:el SKU es Standard o Premium según publicNetworkAccess (checkov no evalúa la condición); el escaneo de imágenes se activa con Defender for Containers
  name: 'acr${replace('call-center-qa-${env}', '-', '')}${take(uniqueString(resourceGroup().id), 6)}'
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

// ---------- Azure AI Speech (solo Entra) ----------
resource speech 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: 'spch-call-center-qa-${env}'
  location: location
  kind: 'SpeechServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  properties: {
    customSubDomainName: 'spch-call-center-qa-${env}-${take(uniqueString(resourceGroup().id), 6)}'
    disableLocalAuth: true
    publicNetworkAccess: 'Enabled'
  }
}

var speechUserRole = 'f2dc8367-1007-4938-bd23-fe263f013447'
var blobDelegatorRole = 'db58b8e5-c6ad-4a2a-8342-4190687cbf4a'

resource agentSpeech 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: speech
  name: guid(speech.id, 'agent', speechUserRole)
  properties: {
    principalId: base.outputs.agentIdentityPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', speechUserRole)
  }
}

resource caseStorage 'Microsoft.Storage/storageAccounts@2023-05-01' existing = {
  name: 'st${take(replace('call-center-qa', '-', ''), 14)}${take(env, 1)}${take(uniqueString(resourceGroup().id), 6)}' // mismo nombre que agent-base.bicep (nombre compacto y sufijo)
}

resource agentDelegator 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: caseStorage
  name: guid(caseStorage.id, 'agent', blobDelegatorRole)
  properties: {
    principalId: base.outputs.agentIdentityPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', blobDelegatorRole)
  }
}

// ---------- jobs: nocturno (02:00 UTC) y semanal (lunes 11:00 UTC) ----------
var storagePrefix = '${base.outputs.storageAccountUrl}${base.outputs.storageContainer}'
var jobEnv = [
  { name: 'AGENT_CLOUD', value: 'azure' }
  { name: 'AZURE_CLIENT_ID', value: base.outputs.agentIdentityClientId }
  { name: 'FOUNDRY_PROJECT_ENDPOINT', value: base.outputs.foundryProjectEndpoint }
  { name: 'AGENT_MODEL_ID', value: 'principal' }
  { name: 'AGENT_FAST_MODEL_ID', value: 'rapido' }
  { name: 'AZURE_STORAGE_ACCOUNT_URL', value: base.outputs.storageAccountUrl }
  { name: 'AGENT_CONTAINER', value: base.outputs.storageContainer }
  { name: 'QA_TRANSCRIBE', value: 'azure' }
  { name: 'QA_LANGUAGE', value: qaLanguage }
  { name: 'SPEECH_ENDPOINT', value: speech.properties.endpoint }
  { name: 'QA_AUDIO_URI_PREFIX', value: storagePrefix }
  { name: 'QA_RAW_URI_PREFIX', value: storagePrefix }
]

module nightlyJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'nightly-job'
  params: {
    name: 'callqa'
    env: env
    job: 'nightly'
    location: location
    logAnalyticsWorkspaceName: 'log-call-center-qa-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/call-center-qa:${imageTag}'
    identityResourceId: resourceId('Microsoft.ManagedIdentity/userAssignedIdentities', 'id-call-center-qa-${env}')
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'qa_agent', 'nightly', '{}']
    cron: '0 2 * * *'
    environmentVariables: jobEnv
  }
}

module weeklyJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'weekly-job'
  params: {
    name: 'callqa'
    env: env
    job: 'weekly'
    location: location
    logAnalyticsWorkspaceName: 'log-call-center-qa-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/call-center-qa:${imageTag}'
    identityResourceId: resourceId('Microsoft.ManagedIdentity/userAssignedIdentities', 'id-call-center-qa-${env}')
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'qa_agent', 'weekly_report', '{}']
    cron: '0 11 * * 1'
    environmentVariables: jobEnv
    environmentId: nightlyJob.outputs.environmentId
    createAcrPull: false
  }
}

output speechEndpoint string = speech.properties.endpoint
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
