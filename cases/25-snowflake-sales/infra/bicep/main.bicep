// Caso 25 en Azure con Bicep. Equivale a infra/terraform/azure: base común, Container Registry, Key Vault propio del
// gateway (flujos de Teams), tareas de resumen semanal y uso (Container Apps Jobs con el usuario de servicio de
// Snowflake por federación de identidades) y gateway en Container Apps con su propia identidad.
// Despliegue:
//   az group create -n rg-snowflake-sales-dev -l eastus2
//   az deployment group create -g rg-snowflake-sales-dev -f main.bicep -p main.bicepparam
// Después: usuario de servicio de Snowflake con las salidas agentIdentityPrincipalId y foundryPrincipalId (README).
// Secreto: az keyvault secret set --vault-name <gatewayVaultName> -n teams-webhooks --file <archivo>   (contenido: {"ventas-metro":"https://..."})

@allowed(['dev', 'staging', 'prod'])
param env string = 'dev'
param location string = resourceGroup().location
@description('Acceso de red público a Foundry, Key Vault, Storage y Container Registry. En prod use false con Private Endpoints (el registro pasa a SKU Premium).')
param publicNetworkAccess bool = true
@description('Implementaciones de modelos en Foundry; ver main.bicepparam')
param modelDeployments array
@description('Tag de la imagen del agente en el ACR (la usan las tareas)')
param imageTag string = 'v1'
@description('Tag de la imagen del gateway en el ACR')
param gatewayImageTag string = 'v1'
@description('Identificador de la cuenta de Snowflake (<org>-<cuenta>)')
param snowflakeAccount string
param snowflakeWarehouse string = 'WH_ASISTENTE_VENTAS'
@description('ID del inquilino de Microsoft Entra ID')
param entraTenantId string
@description('Application ID URI del recurso de Snowflake en Entra ID (api://...): audiencia de los tokens que reenvía el gateway')
param snowflakeAppIdUri string
param snowflakeScope string = 'session:role-any'
param allowedOrigins string = ''
@description('Réplicas máximas del gateway (limita costo y abuso)')
param gatewayMaxReplicas int = 5
@description('Personas o grupos que cargan las URL de los flujos de Teams')
param secretOfficerObjectIds array = []

module base '../../../../platform/infra/bicep/agent-base.bicep' = {
  name: 'agent-base'
  params: {
    name: 'snowflake-sales'
    env: env
    location: location
    modelDeployments: modelDeployments
    publicNetworkAccess: publicNetworkAccess
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  // checkov:skip=CKV_AZURE_163:el SKU es Standard o Premium según publicNetworkAccess (checkov no evalúa la condición); el escaneo de imágenes se activa con Defender for Containers
  name: 'acr${replace('snowflake-sales-${env}', '-', '')}${take(uniqueString(resourceGroup().id), 6)}'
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

// Acceso de personas al runtime (docs/identidad.md): BI y operaciones comerciales
@description('Grupos de Entra ID que pueden usar el agente del runtime (Azure AI User en Foundry)')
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

resource gatewayIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-snowflake-sales-${env}-gateway'
  location: location
}

// Key Vault del gateway: la identidad del agente lee todos los secretos del Key Vault base; en este no tiene rol
module gatewayVault '../../../../platform/infra/bicep/editorial-vault.bicep' = {
  name: 'gateway-vault'
  params: {
    name: 'snowflake-sales-gw'
    env: env
    location: location
    secretOfficerObjectIds: secretOfficerObjectIds
    readerServicePrincipalIds: [gatewayIdentity.properties.principalId]
  }
}

// ---------- Tareas programadas (cron en UTC: lunes 06:00 y día 1 a las 07:00 de Santo Domingo) ----------
var snowEnv = [
  { name: 'SNOWFLAKE_ACCOUNT', value: snowflakeAccount }
  { name: 'SNOWFLAKE_WIF_PROVIDER', value: 'AZURE' }
  { name: 'SNOWFLAKE_USER', value: 'SVC_ASISTENTE_VENTAS' }
  { name: 'SNOWFLAKE_WAREHOUSE', value: snowflakeWarehouse }
  { name: 'SNOWFLAKE_ROLE', value: 'VENTAS_SERVICIO' }
]
var jobEnv = concat([
  { name: 'AGENT_CLOUD', value: 'azure' }
  { name: 'AGENT_ENV', value: env }
  { name: 'AZURE_CLIENT_ID', value: base.outputs.agentIdentityClientId }
  { name: 'MANAGED_IDENTITY_CLIENT_ID', value: base.outputs.agentIdentityClientId }
  { name: 'FOUNDRY_PROJECT_ENDPOINT', value: base.outputs.foundryProjectEndpoint }
  { name: 'AGENT_MODEL_ID', value: 'principal' }
  { name: 'AGENT_FAST_MODEL_ID', value: 'rapido' }
  { name: 'AZURE_STORAGE_ACCOUNT_URL', value: base.outputs.storageAccountUrl }
  { name: 'AGENT_CONTAINER', value: base.outputs.storageContainer }
], snowEnv)
var identityId = resourceId('Microsoft.ManagedIdentity/userAssignedIdentities', 'id-snowflake-sales-${env}')

module weeklyJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'weekly-job'
  params: {
    name: 'snow'
    env: env
    job: 'weekly'
    location: location
    logAnalyticsWorkspaceName: 'log-snowflake-sales-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/snowflake-sales:${imageTag}'
    identityResourceId: identityId
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'snow_agent', 'weekly', '{}']
    cron: '0 10 * * 1'
    environmentVariables: jobEnv
  }
}

module usageJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'usage-job'
  params: {
    name: 'snow'
    env: env
    job: 'usage'
    location: location
    logAnalyticsWorkspaceName: 'log-snowflake-sales-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/snowflake-sales:${imageTag}'
    identityResourceId: identityId
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'snow_agent', 'usage', '{}']
    cron: '0 11 1 * *'
    environmentVariables: jobEnv
    environmentId: weeklyJob.outputs.environmentId
    createAcrPull: false
  }
}

// ---------- Gateway ----------
resource gatewayAcrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: acr
  name: guid(acr.id, gatewayIdentity.id, acrPullRole)
  properties: {
    principalId: gatewayIdentity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPullRole)
  }
}

// Preguntas, auditoría, comentarios y acciones bajo snow/ (ABAC: ruta para leer y escribir, prefijo para listar)
var blobs = 'Microsoft.Storage/storageAccounts/blobServices/containers/blobs'
var gatewayCondition = '((!(ActionMatches{\'${blobs}/read\'} AND NOT SubOperationMatches{\'Blob.List\'}) AND !(ActionMatches{\'${blobs}/write\'}) AND !(ActionMatches{\'${blobs}/add/action\'}) AND !(ActionMatches{\'${blobs}/delete\'})) OR (@Resource[${blobs}:path] StringStartsWith \'snow/\')) AND ((!(ActionMatches{\'${blobs}/read\'} AND SubOperationMatches{\'Blob.List\'})) OR (@Request[${blobs}:prefix] StringStartsWith \'snow/\'))'

module gatewayStorage '../../../../platform/infra/bicep/blob-conditional-role.bicep' = {
  name: 'gateway-storage'
  params: {
    storageAccountName: base.outputs.storageAccountName
    containerName: base.outputs.storageContainer
    groupObjectIds: [gatewayIdentity.properties.principalId]
    principalType: 'ServicePrincipal'
    condition: gatewayCondition
    purpose: 'snow-gateway'
  }
}

resource gateway 'Microsoft.App/containerApps@2024-03-01' = {
  name: 'ca-snowflake-sales-${env}'
  location: location
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${gatewayIdentity.id}': {} } }
  properties: {
    managedEnvironmentId: weeklyJob.outputs.environmentId
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: true, targetPort: 8080, allowInsecure: false }
      registries: [{ server: acr.properties.loginServer, identity: gatewayIdentity.id }]
    }
    template: {
      scale: { minReplicas: env == 'prod' ? 1 : 0, maxReplicas: gatewayMaxReplicas }
      containers: [
        {
          name: 'gateway'
          image: '${acr.properties.loginServer}/snowflake-sales-gateway:${gatewayImageTag}'
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: [
            { name: 'AGENT_CLOUD', value: 'azure' }
            { name: 'AGENT_ENV', value: env }
            { name: 'AZURE_CLIENT_ID', value: gatewayIdentity.properties.clientId }
            { name: 'AZURE_STORAGE_ACCOUNT_URL', value: base.outputs.storageAccountUrl }
            { name: 'AGENT_CONTAINER', value: base.outputs.storageContainer }
            { name: 'ENTRA_TENANT_ID', value: entraTenantId }
            { name: 'ENTRA_AUDIENCE', value: snowflakeAppIdUri }
            { name: 'SNOWFLAKE_SCOPE', value: snowflakeScope }
            { name: 'SNOWFLAKE_ACCOUNT_URL', value: 'https://${toLower(snowflakeAccount)}.snowflakecomputing.com' }
            { name: 'ALLOWED_ORIGINS', value: allowedOrigins }
            { name: 'KEY_VAULT_URI', value: gatewayVault.outputs.vaultUri }
            { name: 'TEAMS_WEBHOOKS_SECRET_ID', value: 'teams-webhooks' }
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
output agentIdentityPrincipalId string = base.outputs.agentIdentityPrincipalId
output foundryPrincipalId string = base.outputs.foundryPrincipalId
output gatewayVaultName string = gatewayVault.outputs.vaultName
output hostedAgentExtraEnv array = snowEnv
