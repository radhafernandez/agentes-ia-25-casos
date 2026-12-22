// Caso 19 en Azure con Bicep: base común + Container Registry + gateway del complemento de Word en Container Apps.
// Despliegue:
//   az group create -n rg-contract-redlining-dev -l eastus2
//   az deployment group create -g rg-contract-redlining-dev -f main.bicep -p main.bicepparam

@allowed(['dev', 'staging', 'prod'])
param env string = 'dev'
param location string = resourceGroup().location
@description('Acceso de red público a Foundry, Key Vault, Storage y Container Registry. En prod use false con Private Endpoints (el registro pasa a SKU Premium).')
param publicNetworkAccess bool = true
@description('Implementaciones de modelos en Foundry; ver main.bicepparam')
param modelDeployments array
@description('Tag de la imagen del gateway en el ACR')
param gatewayImageTag string = 'v1'
@description('ID del inquilino de Microsoft Entra ID')
param entraTenantId string
@description('Audiencias aceptadas, separadas por coma: api://<host-del-gateway>/<client-id> (tokens v1) y <client-id> (tokens v2)')
param entraAudience string
@description('Orígenes adicionales para CORS (normalmente vacío: el panel se sirve desde el mismo gateway)')
param allowedOrigins string = ''
param redlineAuthor string = 'Asistente de contratos (IA)'
@description('Webhook de Teams, Slack o Google Chat para escalamientos (vacío: solo tarea en el almacenamiento)')
param escalationWebhookUrl string = ''

module base '../../../../platform/infra/bicep/agent-base.bicep' = {
  name: 'agent-base'
  params: {
    name: 'contract-redlining'
    env: env
    location: location
    modelDeployments: modelDeployments
    publicNetworkAccess: publicNetworkAccess
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  // checkov:skip=CKV_AZURE_163:el SKU es Standard o Premium según publicNetworkAccess (checkov no evalúa la condición); el escaneo de imágenes se activa con Defender for Containers
  name: 'acr${replace('contract-redlining-${env}', '-', '')}${take(uniqueString(resourceGroup().id), 6)}'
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

// Gateway del complemento de Word: sin secretos; JWT de Entra ID validado en la aplicación (Front Door con WAF en producción)
var identityId = resourceId('Microsoft.ManagedIdentity/userAssignedIdentities', 'id-contract-redlining-${env}')

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: 'log-contract-redlining-${env}'
  dependsOn: [base]
}

resource cae 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-contract-redlining-${env}'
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
  name: 'ca-contract-redlining-${env}'
  location: location
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identityId}': {} } }
  properties: {
    managedEnvironmentId: cae.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: true, targetPort: 8080, allowInsecure: false }
      registries: [{ server: acr.properties.loginServer, identity: identityId }]
    }
    template: {
      scale: { minReplicas: env == 'prod' ? 1 : 0, maxReplicas: 5 }
      containers: [
        {
          name: 'gateway'
          image: '${acr.properties.loginServer}/contract-redlining-gateway:${gatewayImageTag}'
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: [
            { name: 'AGENT_CLOUD', value: 'azure' }
            { name: 'AGENT_ENV', value: env }
            { name: 'AZURE_CLIENT_ID', value: base.outputs.agentIdentityClientId }
            { name: 'FOUNDRY_PROJECT_ENDPOINT', value: base.outputs.foundryProjectEndpoint }
            { name: 'AGENT_MODEL_ID', value: 'principal' }
            { name: 'AGENT_FAST_MODEL_ID', value: 'rapido' }
            { name: 'AZURE_STORAGE_ACCOUNT_URL', value: base.outputs.storageAccountUrl }
            { name: 'AGENT_CONTAINER', value: base.outputs.storageContainer }
            { name: 'ENTRA_TENANT_ID', value: entraTenantId }
            { name: 'ENTRA_AUDIENCE', value: entraAudience }
            { name: 'ALLOWED_ORIGINS', value: allowedOrigins }
            { name: 'GATEWAY_MAX_BYTES', value: '10485760' }
            { name: 'REDLINE_AUTHOR', value: redlineAuthor }
            { name: 'ESCALATION_WEBHOOK_URL', value: escalationWebhookUrl }
          ]
          probes: [{ type: 'Liveness', httpGet: { path: '/healthz', port: 8080 } }]
        }
      ]
    }
  }
  dependsOn: [gatewayAcrPull]
}

output gatewayUrl string = 'https://${gateway.properties.configuration.ingress.fqdn}'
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
