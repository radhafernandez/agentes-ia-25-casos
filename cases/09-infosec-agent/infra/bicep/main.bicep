// Caso 9 en Azure con Bicep: base común + Container Registry para la imagen del hosted agent.
// Despliegue:
//   az group create -n rg-infosec-agent-dev -l eastus2
//   az deployment group create -g rg-infosec-agent-dev -f main.bicep -p main.bicepparam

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
    name: 'infosec-agent'
    env: env
    location: location
    modelDeployments: modelDeployments
    publicNetworkAccess: publicNetworkAccess
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  // checkov:skip=CKV_AZURE_163:el SKU es Standard o Premium según publicNetworkAccess (checkov no evalúa la condición); el escaneo de imágenes se activa con Defender for Containers
  name: 'acr${replace('infosec-agent-${env}', '-', '')}${take(uniqueString(resourceGroup().id), 6)}'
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

// Defender for Cloud: exportación continua de alertas al espacio de Log Analytics del caso
resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: 'log-infosec-agent-${env}'
  dependsOn: [base]
}

resource alertExport 'Microsoft.Security/automations@2023-12-01-preview' = {
  name: 'infosec-${env}-export'
  location: location
  properties: {
    isEnabled: true
    scopes: [{ description: 'Suscripción', scopePath: subscription().id }]
    sources: [{ eventSource: 'Alerts' }]
    actions: [{ actionType: 'Workspace', workspaceResourceId: base.outputs.logAnalyticsWorkspaceId }]
  }
}

var logReaderRole = '73c42c96-874c-492b-b04d-ab87d138a893'

resource agentLogsReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: logs
  name: guid(logs.id, 'agent', logReaderRole)
  properties: {
    principalId: base.outputs.agentIdentityPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', logReaderRole)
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
  { name: 'LOG_ANALYTICS_WORKSPACE_ID', value: logs.properties.customerId }
]
var identityId = resourceId('Microsoft.ManagedIdentity/userAssignedIdentities', 'id-infosec-agent-${env}')

module triageJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'triage-job'
  params: {
    name: 'infosec'
    env: env
    job: 'triage'
    location: location
    logAnalyticsWorkspaceName: 'log-infosec-agent-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/infosec-agent:${imageTag}'
    identityResourceId: identityId
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'infosec_agent', 'triage', '{"hours": 48}']
    cron: '0 * * * *'
    environmentVariables: jobEnv
  }
}

module vulnsJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'vulns-job'
  params: {
    name: 'infosec'
    env: env
    job: 'vulns'
    location: location
    logAnalyticsWorkspaceName: 'log-infosec-agent-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/infosec-agent:${imageTag}'
    identityResourceId: identityId
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'infosec_agent', 'vulns', '{"refresh": true}']
    cron: '0 10 * * *'
    environmentVariables: jobEnv
    environmentId: triageJob.outputs.environmentId
    createAcrPull: false
  }
}

output logAnalyticsWorkspaceGuid string = logs.properties.customerId
output foundryProjectEndpoint string = base.outputs.foundryProjectEndpoint
output storageAccountUrl string = base.outputs.storageAccountUrl
output storageContainer string = base.outputs.storageContainer
output acrLoginServer string = acr.properties.loginServer

// Acceso de personas (docs/identidad.md): grupos de seguridad de Entra ID
@description('Grupos de Entra ID que pueden usar el agente (Azure AI User en Foundry)')
param invokerGroupObjectIds array = []
@description('Prefijos del contenedor que esos grupos pueden leer; vacío: solo usar el agente')
param invokerReadPrefixes array = []
@description('Grupos de Entra ID de líderes del SOC: aprueban o rechazan la contención con scripts/soc_lead.py')
param socLeadGroupObjectIds array = []

module access '../../../../platform/infra/bicep/agent-access.bicep' = {
  name: 'agent-access'
  params: {
    foundryAccountName: base.outputs.foundryAccountName
    storageAccountName: base.outputs.storageAccountName
    containerName: base.outputs.storageContainer
    groupObjectIds: invokerGroupObjectIds
    readPrefixes: invokerReadPrefixes
    writerGroupObjectIds: socLeadGroupObjectIds
    writePrefixes: ['security/incidents/']
  }
}
