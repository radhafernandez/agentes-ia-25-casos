// Caso 2 en Azure con Bicep: base común + Container Registry para la imagen del hosted agent.
// Despliegue:
//   az group create -n rg-buy-sell-agent-dev -l eastus2
//   az deployment group create -g rg-buy-sell-agent-dev -f main.bicep -p main.bicepparam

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
    name: 'buy-sell-agent'
    env: env
    location: location
    modelDeployments: modelDeployments
    publicNetworkAccess: publicNetworkAccess
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  // checkov:skip=CKV_AZURE_163:el SKU es Standard o Premium según publicNetworkAccess (checkov no evalúa la condición); el escaneo de imágenes se activa con Defender for Containers
  name: 'acr${replace('buy-sell-agent-${env}', '-', '')}${take(uniqueString(resourceGroup().id), 6)}'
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

// ---------- Escaneo programado (Container Apps Job con la imagen del agente) ----------
param imageTag string = 'local'
@allowed(['buy', 'sell'])
param agentProfile string = 'buy'
param secUserAgent string
param scanCron string = '*/30 11-23 * * 1-5'

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: 'log-buy-sell-agent-${env}'
}

resource cae 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-buy-sell-agent-${env}'
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
  dependsOn: [base]
}

var acrPullRoleJob = '7f951dda-4ed3-4680-a7ca-43fe172d538d'
var agentIdentityResourceId = resourceId('Microsoft.ManagedIdentity/userAssignedIdentities', 'id-buy-sell-agent-${env}')

resource agentAcrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: acr
  name: guid(acr.id, 'agent-identity', acrPullRoleJob)
  properties: {
    principalId: base.outputs.agentIdentityPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPullRoleJob)
  }
}

resource scanJob 'Microsoft.App/jobs@2024-03-01' = {
  name: 'job-buysell-scan-${env}'
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${agentIdentityResourceId}': {} }
  }
  properties: {
    environmentId: cae.id
    configuration: {
      triggerType: 'Schedule'
      replicaTimeout: 1800
      replicaRetryLimit: 1
      scheduleTriggerConfig: { cronExpression: scanCron, parallelism: 1, replicaCompletionCount: 1 }
      registries: [{ server: acr.properties.loginServer, identity: agentIdentityResourceId }]
    }
    template: {
      containers: [
        {
          name: 'scan'
          image: '${acr.properties.loginServer}/buy-sell-agent:${imageTag}'
          command: ['python', '-m', 'buysell_agent.jobs', 'scan']
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: [
            { name: 'AGENT_CLOUD', value: 'azure' }
            { name: 'AGENT_PROFILE', value: agentProfile }
            { name: 'AZURE_CLIENT_ID', value: base.outputs.agentIdentityClientId }
            { name: 'FOUNDRY_PROJECT_ENDPOINT', value: base.outputs.foundryProjectEndpoint }
            { name: 'AGENT_MODEL_ID', value: 'principal' }
            { name: 'AGENT_FAST_MODEL_ID', value: 'rapido' }
            { name: 'AZURE_STORAGE_ACCOUNT_URL', value: base.outputs.storageAccountUrl }
            { name: 'AGENT_CONTAINER', value: base.outputs.storageContainer }
            { name: 'SEC_USER_AGENT', value: secUserAgent }
          ]
        }
      ]
    }
  }
  dependsOn: [agentAcrPull]
}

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
