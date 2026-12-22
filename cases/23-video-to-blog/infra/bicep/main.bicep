// Caso 23 en Azure con Bicep. Equivale a infra/terraform/azure: base común, Container Registry, Azure AI Speech (solo
// Entra ID), procesamiento cada 15 minutos y reporte mensual (Container Apps Jobs), Key Vault editorial para WordPress
// (el agente no tiene acceso) y rol del editor con condición ABAC.
// Despliegue:
//   az group create -n rg-video-to-blog-dev -l eastus2
//   az deployment group create -g rg-video-to-blog-dev -f main.bicep -p main.bicepparam

@allowed(['dev', 'staging', 'prod'])
param env string = 'dev'
param location string = resourceGroup().location
@description('Acceso de red público a Foundry, Key Vault, Storage y Container Registry. En prod use false con Private Endpoints (el registro pasa a SKU Premium).')
param publicNetworkAccess bool = true
@description('Implementaciones de modelos en Foundry; ver main.bicepparam')
param modelDeployments array
param imageTag string = 'v1'

module base '../../../../platform/infra/bicep/agent-base.bicep' = {
  name: 'agent-base'
  params: {
    name: 'video-to-blog'
    env: env
    location: location
    modelDeployments: modelDeployments
    publicNetworkAccess: publicNetworkAccess
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  // checkov:skip=CKV_AZURE_163:el SKU es Standard o Premium según publicNetworkAccess (checkov no evalúa la condición); el escaneo de imágenes se activa con Defender for Containers
  name: 'acr${replace('video-to-blog-${env}', '-', '')}${take(uniqueString(resourceGroup().id), 6)}'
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

// ---------- Azure AI Speech ----------
resource speech 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: 'spch-video-to-blog-${env}'
  location: location
  kind: 'SpeechServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  properties: {
    customSubDomainName: 'spch-video-to-blog-${env}-${take(uniqueString(subscription().id), 6)}'
    disableLocalAuth: true
    publicNetworkAccess: 'Enabled' // hosted agent y tareas sin IP fija; autenticación solo con Entra ID
  }
}

var speechUser = 'f2dc8367-1007-4938-bd23-fe263f013447'
var blobDelegator = 'db58b8e5-c6ad-4a2a-8342-4190687cbf4a'

resource agentSpeech 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: speech
  name: guid(speech.id, 'agent', speechUser)
  properties: {
    principalId: base.outputs.agentIdentityPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', speechUser)
  }
}

// SAS de delegación de usuario (sin llaves de cuenta) para que Speech lea el audio
module delegator '../../../../platform/infra/bicep/storage-role.bicep' = {
  name: 'agent-blob-delegator'
  params: {
    storageAccountName: base.outputs.storageAccountName
    principalId: base.outputs.agentIdentityPrincipalId
    roleDefinitionId: blobDelegator
    purpose: 'speech-sas'
  }
}

// ---------- Tareas programadas (cron en UTC) ----------
@description('Deployment del revisor de fidelidad, distinto del redactor (vacío: el modelo rápido)')
param reviewModelDeployment string = ''

var videoEnv = concat([
  { name: 'TRANSCRIBE_PROVIDER', value: 'azure' }
  { name: 'SPEECH_ENDPOINT', value: 'https://${speech.properties.customSubDomainName}.cognitiveservices.azure.com' }
], empty(reviewModelDeployment) ? [] : [{ name: 'AGENT_REVIEW_MODEL_ID', value: reviewModelDeployment }])
var jobEnv = concat([
  { name: 'AGENT_CLOUD', value: 'azure' }
  { name: 'AGENT_ENV', value: env }
  { name: 'AZURE_CLIENT_ID', value: base.outputs.agentIdentityClientId }
  { name: 'FOUNDRY_PROJECT_ENDPOINT', value: base.outputs.foundryProjectEndpoint }
  { name: 'AGENT_MODEL_ID', value: 'principal' }
  { name: 'AGENT_FAST_MODEL_ID', value: 'rapido' }
  { name: 'AZURE_STORAGE_ACCOUNT_URL', value: base.outputs.storageAccountUrl }
  { name: 'AGENT_CONTAINER', value: base.outputs.storageContainer }
], videoEnv)
var identityId = resourceId('Microsoft.ManagedIdentity/userAssignedIdentities', 'id-video-to-blog-${env}')

module processJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'process-job'
  params: {
    name: 'video'
    env: env
    job: 'process'
    location: location
    logAnalyticsWorkspaceName: 'log-video-to-blog-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/video-to-blog:${imageTag}'
    identityResourceId: identityId
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'video_agent', 'process', '{}']
    cron: '*/15 * * * *'
    timeoutSeconds: 3600
    environmentVariables: jobEnv
  }
}

module reportJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'report-job'
  params: {
    name: 'video'
    env: env
    job: 'report'
    location: location
    logAnalyticsWorkspaceName: 'log-video-to-blog-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/video-to-blog:${imageTag}'
    identityResourceId: identityId
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'video_agent', 'report', '{}']
    cron: '0 11 1 * *'
    environmentVariables: jobEnv
    environmentId: processJob.outputs.environmentId
    createAcrPull: false
  }
}

// ---------- Editor ----------
@description('Grupos de Entra ID del equipo editorial: validan citas, aprueban, publican y retiran con scripts/editor.py')
param editorGroupObjectIds array = []
@description('Quienes cargan la credencial de WordPress en el Key Vault editorial')
param secretOfficerObjectIds array = []

module editorialVault '../../../../platform/infra/bicep/editorial-vault.bicep' = if (!empty(editorGroupObjectIds)) {
  name: 'editorial-vault'
  params: {
    name: 'video-to-blog'
    env: env
    location: location
    readerGroupObjectIds: editorGroupObjectIds
    secretOfficerObjectIds: secretOfficerObjectIds
  }
}

var blobs = 'Microsoft.Storage/storageAccounts/blobServices/containers/blobs'
var editorPaths = [for p in ['state', 'drafts', 'out', 'audit', 'guest-review', 'frames', 'transcripts', 'audio']: '@Resource[${blobs}:path] StringStartsWith \'video/${p}/\'']
var editorCondition = '((!(ActionMatches{\'${blobs}/read\'} AND NOT SubOperationMatches{\'Blob.List\'})) OR (@Resource[${blobs}:path] StringStartsWith \'video/\')) AND ((!(ActionMatches{\'${blobs}/read\'} AND SubOperationMatches{\'Blob.List\'})) OR (@Request[${blobs}:prefix] StringStartsWith \'video/\')) AND ((!(ActionMatches{\'${blobs}/write\'}) AND !(ActionMatches{\'${blobs}/add/action\'}) AND !(ActionMatches{\'${blobs}/delete\'})) OR (${join(editorPaths, ' OR ')}))'

module editor '../../../../platform/infra/bicep/blob-conditional-role.bicep' = if (!empty(editorGroupObjectIds)) {
  name: 'video-editor'
  params: {
    storageAccountName: base.outputs.storageAccountName
    containerName: base.outputs.storageContainer
    groupObjectIds: editorGroupObjectIds
    condition: editorCondition
    purpose: 'video-editor'
  }
}

output speechEndpoint string = 'https://${speech.properties.customSubDomainName}.cognitiveservices.azure.com'
output hostedAgentExtraEnv array = videoEnv
output editorialKeyVaultName string = empty(editorGroupObjectIds) ? '' : editorialVault!.outputs.vaultName
