// Caso 24 en Azure con Bicep. Equivale a infra/terraform/azure: base común, Container Registry, llave RSA de Key Vault
// que envuelve la bóveda de tokens (solo la identidad del gateway la usa), tareas de higiene y reporte (Container Apps
// Jobs con el usuario de integración de solo lectura) y gateway en Container Apps con su propia identidad.
// Despliegue (dos fases por la URI de redirección; ver README):
//   az group create -n rg-salesforce-assistant-dev -l eastus2
//   az deployment group create -g rg-salesforce-assistant-dev -f main.bicep -p main.bicepparam
// Secretos (después del primer despliegue):
//   az keyvault secret set --vault-name <kv> -n sf-integration --file <archivo>   (contenido: {"client_id":"...","client_secret":"..."})
//   az keyvault secret set --vault-name <kv> -n sf-user-app --file <archivo>   (solo si sfAppRequiresSecret)   (contenido: <secreto>)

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
@description('https://<dominio>.my.salesforce.com')
param sfLoginUrl string
@description('Consumer key de la External Client App')
param sfClientId string
@description('<gatewayUrl>/api/salesforce/callback; vacío en el primer despliegue')
param sfRedirectUri string = ''
@description('true si la External Client App exige secreto además de PKCE')
param sfAppRequiresSecret bool = false
@description('ID del inquilino de Microsoft Entra ID')
param entraTenantId string
@description('Audiencias aceptadas, separadas por coma: api://<host-del-gateway>/<client-id> y <client-id>')
param entraAudience string
param allowedOrigins string = ''
@description('Réplicas máximas del gateway (limita costo y abuso)')
param gatewayMaxReplicas int = 5

module base '../../../../platform/infra/bicep/agent-base.bicep' = {
  name: 'agent-base'
  params: {
    name: 'salesforce-assistant'
    env: env
    location: location
    modelDeployments: modelDeployments
    publicNetworkAccess: publicNetworkAccess
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  // checkov:skip=CKV_AZURE_163:el SKU es Standard o Premium según publicNetworkAccess (checkov no evalúa la condición); el escaneo de imágenes se activa con Defender for Containers
  name: 'acr${replace('salesforce-assistant-${env}', '-', '')}${take(uniqueString(resourceGroup().id), 6)}'
  location: location
  sku: { name: publicNetworkAccess ? 'Standard' : 'Premium' }
  properties: {
    adminUserEnabled: false
    publicNetworkAccess: publicNetworkAccess ? 'Enabled' : 'Disabled'
  }
}

var acrPullRole = '7f951dda-4ed3-4680-a7ca-43fe172d538d'
var cryptoUser = '12338af0-0e69-4776-bea7-57ae8d297424'
var readerRoleId = '4633458b-17de-408a-b874-0445c86b69e6'
var azureAiUser = '53ca6127-db72-4b80-b1b0-d745d6d5456d'

resource foundryAcrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: acr
  name: guid(acr.id, 'foundry', acrPullRole)
  properties: {
    principalId: base.outputs.foundryPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPullRole)
  }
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

// ---------- Llave de la bóveda de tokens ----------
// Se crea por el plano de control (sin rol de datos para quien despliega). La identidad del agente solo tiene Secrets
// User sobre la bóveda: no puede usar llaves. La del gateway tiene Crypto User solo sobre esta llave.
// El nombre repite la regla de agent-base.bicep (kv + 14 letras del caso + inicial del entorno + sufijo)
resource kv 'Microsoft.KeyVault/vaults@2023-07-01' existing = {
  name: 'kv${take(replace('salesforce-assistant', '-', ''), 14)}${take(env, 1)}${take(uniqueString(resourceGroup().id), 6)}'
  dependsOn: [base]
}

resource tokensKey 'Microsoft.KeyVault/vaults/keys@2023-07-01' = {
  // checkov:skip=CKV_AZURE_112:Llave de software (Key Vault estándar); use Premium con RSA-HSM si la política lo exige
  parent: kv
  name: 'sf-refresh-tokens'
  properties: {
    kty: 'RSA'
    keySize: 3072
    keyOps: ['wrapKey', 'unwrapKey']
    rotationPolicy: {
      attributes: { expiryTime: 'P2Y' }
      lifetimeActions: [
        { trigger: { timeBeforeExpiry: 'P30D' }, action: { type: 'rotate' } }
        { trigger: { timeBeforeExpiry: 'P30D' }, action: { type: 'notify' } }
      ]
    }
  }
}

resource gatewayIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-salesforce-assistant-${env}-gateway'
  location: location
}

resource gatewayTokens 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: tokensKey
  name: guid(tokensKey.id, gatewayIdentity.id, cryptoUser)
  properties: {
    principalId: gatewayIdentity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', cryptoUser)
  }
}

resource userAppSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' existing = if (sfAppRequiresSecret) {
  parent: kv
  name: 'sf-user-app'
}

// El secreto debe existir antes de asignar el rol: cárguelo y vuelva a desplegar con sfAppRequiresSecret = true
resource gatewayUserApp 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (sfAppRequiresSecret) {
  scope: userAppSecret
  name: guid(kv.id, gatewayIdentity.id, 'sf-user-app')
  properties: {
    principalId: gatewayIdentity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', readerRoleId)
  }
}

// ---------- Tareas programadas (cron en UTC: lunes 06:00 y día 1 a las 07:00 de Santo Domingo) ----------
var salesEnv = [
  { name: 'SF_LOGIN_URL', value: sfLoginUrl }
  { name: 'SF_INTEGRATION_SECRET_ID', value: 'sf-integration' }
  { name: 'KEY_VAULT_URI', value: base.outputs.keyVaultUri }
]
var jobEnv = concat([
  { name: 'AGENT_CLOUD', value: 'azure' }
  { name: 'AGENT_ENV', value: env }
  { name: 'AZURE_CLIENT_ID', value: base.outputs.agentIdentityClientId }
  { name: 'FOUNDRY_PROJECT_ENDPOINT', value: base.outputs.foundryProjectEndpoint }
  { name: 'AGENT_MODEL_ID', value: 'principal' }
  { name: 'AGENT_FAST_MODEL_ID', value: 'rapido' }
  { name: 'AZURE_STORAGE_ACCOUNT_URL', value: base.outputs.storageAccountUrl }
  { name: 'AGENT_CONTAINER', value: base.outputs.storageContainer }
], salesEnv)
var identityId = resourceId('Microsoft.ManagedIdentity/userAssignedIdentities', 'id-salesforce-assistant-${env}')

module hygieneJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'hygiene-job'
  params: {
    name: 'sales'
    env: env
    job: 'hygiene'
    location: location
    logAnalyticsWorkspaceName: 'log-salesforce-assistant-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/salesforce-assistant:${imageTag}'
    identityResourceId: identityId
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'sf_agent', 'hygiene', '{}']
    cron: '0 10 * * 1'
    environmentVariables: jobEnv
  }
}

module reportJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'report-job'
  params: {
    name: 'sales'
    env: env
    job: 'report'
    location: location
    logAnalyticsWorkspaceName: 'log-salesforce-assistant-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/salesforce-assistant:${imageTag}'
    identityResourceId: identityId
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'sf_agent', 'report', '{}']
    cron: '0 11 1 * *'
    environmentVariables: jobEnv
    environmentId: hygieneJob.outputs.environmentId
    createAcrPull: false
  }
}

// ---------- Gateway ----------
resource foundry 'Microsoft.CognitiveServices/accounts@2024-10-01' existing = {
  name: 'aif-salesforce-assistant-${env}'
  dependsOn: [base]
}

resource gatewayModels 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: foundry
  name: guid(foundry.id, gatewayIdentity.id, azureAiUser)
  properties: {
    principalId: gatewayIdentity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', azureAiUser)
  }
}

resource gatewayAcrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: acr
  name: guid(acr.id, gatewayIdentity.id, acrPullRole)
  properties: {
    principalId: gatewayIdentity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPullRole)
  }
}

// Propuestas, auditoría, tokens cifrados y estados de OAuth bajo sf/ (ABAC: ruta para leer y escribir, prefijo para listar)
var blobs = 'Microsoft.Storage/storageAccounts/blobServices/containers/blobs'
var gatewayCondition = '((!(ActionMatches{\'${blobs}/read\'} AND NOT SubOperationMatches{\'Blob.List\'}) AND !(ActionMatches{\'${blobs}/write\'}) AND !(ActionMatches{\'${blobs}/add/action\'}) AND !(ActionMatches{\'${blobs}/delete\'})) OR (@Resource[${blobs}:path] StringStartsWith \'sf/\')) AND ((!(ActionMatches{\'${blobs}/read\'} AND SubOperationMatches{\'Blob.List\'})) OR (@Request[${blobs}:prefix] StringStartsWith \'sf/\'))'

module gatewayStorage '../../../../platform/infra/bicep/blob-conditional-role.bicep' = {
  name: 'gateway-storage'
  params: {
    storageAccountName: base.outputs.storageAccountName
    containerName: base.outputs.storageContainer
    groupObjectIds: [gatewayIdentity.properties.principalId]
    principalType: 'ServicePrincipal'
    condition: gatewayCondition
    purpose: 'sf-gateway'
  }
}

resource gateway 'Microsoft.App/containerApps@2024-03-01' = {
  name: 'ca-salesforce-assistant-${env}'
  location: location
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${gatewayIdentity.id}': {} } }
  properties: {
    managedEnvironmentId: hygieneJob.outputs.environmentId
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
          image: '${acr.properties.loginServer}/salesforce-assistant-gateway:${gatewayImageTag}'
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: [
            { name: 'AGENT_CLOUD', value: 'azure' }
            { name: 'AGENT_ENV', value: env }
            { name: 'AZURE_CLIENT_ID', value: gatewayIdentity.properties.clientId }
            { name: 'FOUNDRY_PROJECT_ENDPOINT', value: base.outputs.foundryProjectEndpoint }
            { name: 'AGENT_MODEL_ID', value: 'principal' }
            { name: 'AGENT_FAST_MODEL_ID', value: 'rapido' }
            { name: 'AZURE_STORAGE_ACCOUNT_URL', value: base.outputs.storageAccountUrl }
            { name: 'AGENT_CONTAINER', value: base.outputs.storageContainer }
            { name: 'ENTRA_TENANT_ID', value: entraTenantId }
            { name: 'ENTRA_AUDIENCE', value: entraAudience }
            { name: 'ALLOWED_ORIGINS', value: allowedOrigins }
            { name: 'SF_LOGIN_URL', value: sfLoginUrl }
            { name: 'SF_CLIENT_ID', value: sfClientId }
            { name: 'SF_REDIRECT_URI', value: sfRedirectUri }
            { name: 'SF_CLIENT_SECRET_ID', value: sfAppRequiresSecret ? 'sf-user-app' : '' }
            { name: 'KEY_VAULT_URI', value: base.outputs.keyVaultUri }
            { name: 'TOKEN_VAULT', value: 'azure' }
            { name: 'TOKEN_KEY_ID', value: tokensKey.properties.keyUri }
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
output keyVaultUri string = base.outputs.keyVaultUri
output tokenKeyId string = tokensKey.properties.keyUri
output hostedAgentExtraEnv array = salesEnv
