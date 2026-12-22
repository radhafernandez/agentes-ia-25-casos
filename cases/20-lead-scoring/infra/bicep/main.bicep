// Caso 20 en Azure con Bicep: base común + Container Registry + tareas (leads nuevos, reentrenamiento, monitoreo).
// Secretos en el Key Vault del caso con la CLI (lead-crm, lead-enrichment); ver README, fase 1.
// Despliegue:
//   az group create -n rg-lead-scoring-dev -l eastus2
//   az deployment group create -g rg-lead-scoring-dev -f main.bicep -p main.bicepparam

@allowed(['dev', 'staging', 'prod'])
param env string = 'dev'
param location string = resourceGroup().location
@description('Acceso de red público a Foundry, Key Vault, Storage y Container Registry. En prod use false con Private Endpoints (el registro pasa a SKU Premium).')
param publicNetworkAccess bool = true
@description('Implementaciones de modelos en Foundry; ver main.bicepparam')
param modelDeployments array
@description('Tag de la imagen del agente en el ACR (la usan las tareas)')
param imageTag string = 'v1'
@allowed(['local', 'hubspot', 'salesforce', 'dynamics'])
param crmProvider string = 'local'
param dynamicsUrl string = ''
@description('Dynamics con credencial en Key Vault; false: identidad administrada del agente como usuario de aplicación')
param dynamicsUseSecret bool = false
@allowed(['local', 'http'])
param enrichmentProvider string = 'local'
param enrichmentUrl string = ''
param alertWebhookUrl string = ''

module base '../../../../platform/infra/bicep/agent-base.bicep' = {
  name: 'agent-base'
  params: {
    name: 'lead-scoring'
    env: env
    location: location
    modelDeployments: modelDeployments
    publicNetworkAccess: publicNetworkAccess
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  // checkov:skip=CKV_AZURE_163:el SKU es Standard o Premium según publicNetworkAccess (checkov no evalúa la condición); el escaneo de imágenes se activa con Defender for Containers
  name: 'acr${replace('lead-scoring-${env}', '-', '')}${take(uniqueString(resourceGroup().id), 6)}'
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

var crmSecretName = {
  hubspot: 'HUBSPOT_TOKEN'
  salesforce: 'SALESFORCE_CREDENTIALS'
  dynamics: 'DYNAMICS_CREDENTIALS'
}
var crmUsesSecret = crmProvider != 'local' && (crmProvider != 'dynamics' || dynamicsUseSecret)
var secretEnv = concat(crmUsesSecret ? [{ name: '${crmSecretName[crmProvider]}_SECRET_ID', value: 'lead-crm' }] : [],
  enrichmentProvider == 'http' ? [{ name: 'ENRICHMENT_API_KEY_SECRET_ID', value: 'lead-enrichment' }] : [])
var jobEnv = concat([
  { name: 'AGENT_CLOUD', value: 'azure' }
  { name: 'AGENT_ENV', value: env }
  { name: 'AZURE_CLIENT_ID', value: base.outputs.agentIdentityClientId }
  { name: 'FOUNDRY_PROJECT_ENDPOINT', value: base.outputs.foundryProjectEndpoint }
  { name: 'AGENT_MODEL_ID', value: 'principal' }
  { name: 'AGENT_FAST_MODEL_ID', value: 'rapido' }
  { name: 'AZURE_STORAGE_ACCOUNT_URL', value: base.outputs.storageAccountUrl }
  { name: 'AGENT_CONTAINER', value: base.outputs.storageContainer }
  { name: 'KEY_VAULT_URI', value: base.outputs.keyVaultUri }
  { name: 'CRM_PROVIDER', value: crmProvider }
  { name: 'DYNAMICS_URL', value: dynamicsUrl }
  { name: 'ENRICHMENT_PROVIDER', value: enrichmentProvider }
  { name: 'ENRICHMENT_URL', value: enrichmentUrl }
  { name: 'ALERT_WEBHOOK_URL', value: alertWebhookUrl }
], secretEnv)
var identityId = resourceId('Microsoft.ManagedIdentity/userAssignedIdentities', 'id-lead-scoring-${env}')

module scoreJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'score-job'
  params: {
    name: 'leads'
    env: env
    job: 'score'
    location: location
    logAnalyticsWorkspaceName: 'log-lead-scoring-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/lead-scoring:${imageTag}'
    identityResourceId: identityId
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'lead_agent', 'score_pending', '{}']
    cron: '*/15 * * * *'
    environmentVariables: jobEnv
  }
}

module trainJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'train-job'
  params: {
    name: 'leads'
    env: env
    job: 'train'
    location: location
    logAnalyticsWorkspaceName: 'log-lead-scoring-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/lead-scoring:${imageTag}'
    identityResourceId: identityId
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'lead_agent', 'train', '{}']
    cron: '0 3 1 * *'
    environmentVariables: jobEnv
    environmentId: scoreJob.outputs.environmentId
    createAcrPull: false
  }
}

module monitorJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'monitor-job'
  params: {
    name: 'leads'
    env: env
    job: 'monitor'
    location: location
    logAnalyticsWorkspaceName: 'log-lead-scoring-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/lead-scoring:${imageTag}'
    identityResourceId: identityId
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'lead_agent', 'monitor', '{}']
    cron: '0 11 * * *'
    environmentVariables: jobEnv
    environmentId: scoreJob.outputs.environmentId
    createAcrPull: false
  }
}

output keyVaultUri string = base.outputs.keyVaultUri
output foundryProjectEndpoint string = base.outputs.foundryProjectEndpoint
output storageAccountUrl string = base.outputs.storageAccountUrl
output storageContainer string = base.outputs.storageContainer
output acrLoginServer string = acr.properties.loginServer

// Acceso de personas (docs/identidad.md): grupos de seguridad de Entra ID
@description('Grupos de Entra ID que pueden usar el agente (Azure AI User en Foundry)')
param invokerGroupObjectIds array = []
@description('Prefijos del contenedor que esos grupos pueden leer; vacío: solo usar el agente')
param invokerReadPrefixes array = []
@description('Grupos de Entra ID que publican modelos con scripts/promote_model.py (el agente no puede)')
param modelOwnerGroupObjectIds array = []

module access '../../../../platform/infra/bicep/agent-access.bicep' = {
  name: 'agent-access'
  params: {
    foundryAccountName: base.outputs.foundryAccountName
    storageAccountName: base.outputs.storageAccountName
    containerName: base.outputs.storageContainer
    groupObjectIds: invokerGroupObjectIds
    readPrefixes: invokerReadPrefixes
    writerGroupObjectIds: modelOwnerGroupObjectIds
    writePrefixes: ['leads/models/', 'leads/audit/']
  }
}
