// Caso 11 en Azure con Bicep: base común + Container Registry para la imagen del hosted agent.
// Despliegue:
//   az group create -n rg-support-chatbot-dev -l eastus2
//   az deployment group create -g rg-support-chatbot-dev -f main.bicep -p main.bicepparam

@allowed(['dev', 'staging', 'prod'])
param env string = 'dev'
param location string = resourceGroup().location
@description('Acceso de red público a Foundry, Key Vault, Storage y Container Registry. En prod use false con Private Endpoints (el registro pasa a SKU Premium).')
param publicNetworkAccess bool = true
@description('Implementaciones de modelos en Foundry; ver main.bicepparam')
param modelDeployments array
param gatewayImageTag string = 'v1'
@description('Orígenes permitidos para CORS, separados por coma')
param allowedOrigins string = ''
param backendUrl string = ''
@description('JWKS del IdP para validar JWT RS256 de los clientes (vacío: HS256 con jwt-secret)')
param jwtJwksUrl string = ''
@description('Emisor y audiencia esperados en los JWT (configúrelos en producción)')
param jwtIssuer string = ''
param jwtAudience string = ''

module base '../../../../platform/infra/bicep/agent-base.bicep' = {
  name: 'agent-base'
  params: {
    name: 'support-chatbot'
    env: env
    location: location
    modelDeployments: modelDeployments
    publicNetworkAccess: publicNetworkAccess
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  // checkov:skip=CKV_AZURE_163:el SKU es Standard o Premium según publicNetworkAccess (checkov no evalúa la condición); el escaneo de imágenes se activa con Defender for Containers
  name: 'acr${replace('support-chatbot-${env}', '-', '')}${take(uniqueString(resourceGroup().id), 6)}'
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

// Gateway web del chatbot en Container Apps; secretos jwt-secret y backend-api-key en el Key Vault del caso
var identityId = resourceId('Microsoft.ManagedIdentity/userAssignedIdentities', 'id-support-chatbot-${env}')

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: 'log-support-chatbot-${env}'
  dependsOn: [base]
}

resource cae 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-support-chatbot-${env}'
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: { customerId: logs.properties.customerId, sharedKey: logs.listKeys().primarySharedKey }
    }
  }
}

resource gatewayAcrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: acr
  name: guid(acr.id, identityId, acrPullRole)
  properties: {
    principalId: base.outputs.agentIdentityPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPullRole)
  }
}

resource gateway 'Microsoft.App/containerApps@2024-03-01' = {
  name: 'ca-support-chatbot-${env}'
  location: location
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identityId}': {} } }
  properties: {
    managedEnvironmentId: cae.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: true, targetPort: 8080 }
      registries: [{ server: acr.properties.loginServer, identity: identityId }]
      secrets: [
        { name: 'jwt-secret', keyVaultUrl: '${base.outputs.keyVaultUri}secrets/jwt-secret', identity: identityId }
        { name: 'backend-api-key', keyVaultUrl: '${base.outputs.keyVaultUri}secrets/backend-api-key', identity: identityId }
      ]
    }
    template: {
      scale: { minReplicas: 1, maxReplicas: 5 }
      containers: [
        {
          name: 'gateway'
          image: '${acr.properties.loginServer}/support-chatbot-gateway:${gatewayImageTag}'
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: [
            { name: 'AGENT_CLOUD', value: 'azure' }
            { name: 'AZURE_CLIENT_ID', value: base.outputs.agentIdentityClientId }
            { name: 'FOUNDRY_PROJECT_ENDPOINT', value: base.outputs.foundryProjectEndpoint }
            { name: 'AGENT_MODEL_ID', value: 'principal' }
            { name: 'AGENT_FAST_MODEL_ID', value: 'rapido' }
            { name: 'AZURE_STORAGE_ACCOUNT_URL', value: base.outputs.storageAccountUrl }
            { name: 'AGENT_CONTAINER', value: base.outputs.storageContainer }
            { name: 'JWT_SECRET', secretRef: 'jwt-secret' }
            { name: 'BACKEND_API_KEY', secretRef: 'backend-api-key' }
            { name: 'ALLOWED_ORIGINS', value: allowedOrigins }
            { name: 'BACKEND_URL', value: backendUrl }
            { name: 'JWT_JWKS_URL', value: jwtJwksUrl }
            { name: 'JWT_ISSUER', value: jwtIssuer }
            { name: 'JWT_AUDIENCE', value: jwtAudience }
          ]
          probes: [{ type: 'Liveness', httpGet: { path: '/healthz', port: 8080 } }]
        }
      ]
    }
  }
  dependsOn: [gatewayAcrPull]
}

output chatUrl string = 'https://${gateway.properties.configuration.ingress.fqdn}'

module dailyReport '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'daily-report-job'
  params: {
    name: 'support'
    env: env
    job: 'report'
    location: location
    logAnalyticsWorkspaceName: 'log-support-chatbot-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/support-chatbot-gateway:${gatewayImageTag}'
    identityResourceId: identityId
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'support_agent', 'report', '{"yesterday": true}']
    cron: '0 6 * * *'
    environmentId: cae.id
    createAcrPull: false
    environmentVariables: [
      { name: 'AGENT_CLOUD', value: 'azure' }
      { name: 'AZURE_CLIENT_ID', value: base.outputs.agentIdentityClientId }
      { name: 'FOUNDRY_PROJECT_ENDPOINT', value: base.outputs.foundryProjectEndpoint }
      { name: 'AGENT_MODEL_ID', value: 'principal' }
      { name: 'AGENT_FAST_MODEL_ID', value: 'rapido' }
      { name: 'AZURE_STORAGE_ACCOUNT_URL', value: base.outputs.storageAccountUrl }
      { name: 'AGENT_CONTAINER', value: base.outputs.storageContainer }
    ]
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
