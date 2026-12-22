// Caso 14 en Azure con Bicep: base común + Container Registry + PostgreSQL Flexible Server (solo Entra) + job semanal.
// Despliegue:
//   az group create -n rg-database-assistant-dev -l eastus2
//   az deployment group create -g rg-database-assistant-dev -f main.bicep -p main.bicepparam

@allowed(['dev', 'staging', 'prod'])
param env string = 'dev'
param location string = resourceGroup().location
@description('Acceso de red público a Foundry, Key Vault, Storage y Container Registry. En prod use false con Private Endpoints (el registro pasa a SKU Premium).')
param publicNetworkAccess bool = true
@description('Implementaciones de modelos en Foundry; ver main.bicepparam')
param modelDeployments array
@description('UPN del usuario o nombre del grupo administrador de Entra del servidor PostgreSQL')
param dbAdminPrincipalName string
@description('Object ID del administrador de Entra')
param dbAdminObjectId string
@allowed(['User', 'Group', 'ServicePrincipal'])
param dbAdminPrincipalType string = 'User'
@description('IP públicas del administrador para scripts/seed.py')
param adminIpAddresses array = []
param dbName string = 'distribuidora'
param dbVersion string = '17'
param dbSkuName string = 'Standard_B1ms'
param dbSkuTier string = 'Burstable'
param imageTag string = 'v1'

module base '../../../../platform/infra/bicep/agent-base.bicep' = {
  name: 'agent-base'
  params: {
    name: 'database-assistant'
    env: env
    location: location
    modelDeployments: modelDeployments
    publicNetworkAccess: publicNetworkAccess
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  // checkov:skip=CKV_AZURE_163:el SKU es Standard o Premium según publicNetworkAccess (checkov no evalúa la condición); el escaneo de imágenes se activa con Defender for Containers
  name: 'acr${replace('database-assistant-${env}', '-', '')}${take(uniqueString(resourceGroup().id), 6)}'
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

// ---------- PostgreSQL ----------
var dbServerName = 'psql-dbassist-${env}-${substring(uniqueString(resourceGroup().id), 0, 6)}'
var dbAgentUser = 'id-database-assistant-${env}'

resource pg 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: dbServerName
  location: location
  sku: { name: dbSkuName, tier: dbSkuTier }
  properties: {
    version: dbVersion
    authConfig: { activeDirectoryAuth: 'Enabled', passwordAuth: 'Disabled', tenantId: subscription().tenantId }
    storage: { storageSizeGB: 32, autoGrow: 'Enabled' }
    backup: { backupRetentionDays: 14, geoRedundantBackup: env == 'prod' ? 'Enabled' : 'Disabled' }
    network: { publicNetworkAccess: 'Enabled' }
    highAvailability: { mode: env == 'prod' ? 'ZoneRedundant' : 'Disabled' }
  }
}

resource pgAdmin 'Microsoft.DBforPostgreSQL/flexibleServers/administrators@2024-08-01' = {
  parent: pg
  name: dbAdminObjectId
  properties: { principalType: dbAdminPrincipalType, principalName: dbAdminPrincipalName, tenantId: subscription().tenantId }
}

resource pgDb 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = {
  parent: pg
  name: dbName
  properties: { charset: 'UTF8', collation: 'en_US.utf8' }
}

var pgParams = [
  { name: 'azure.extensions', value: 'PG_STAT_STATEMENTS,PGAUDIT' }
  { name: 'pg_stat_statements.track', value: 'top' }
  { name: 'pgaudit.log', value: 'ddl,role' }
  { name: 'log_checkpoints', value: 'on' }
  { name: 'log_connections', value: 'on' }
  { name: 'log_disconnections', value: 'on' }
  { name: 'connection_throttle.enable', value: 'on' }
  { name: 'require_secure_transport', value: 'on' }
]

@batchSize(1)
resource pgConfig 'Microsoft.DBforPostgreSQL/flexibleServers/configurations@2024-08-01' = [for p in pgParams: {
  parent: pg
  name: p.name
  properties: { value: p.value, source: 'user-override' }
  dependsOn: [pgAdmin]
}]

// Hosted agent y job de Container Apps sin IP fija: regla "Azure services"; autenticación solo con token de Entra
resource pgAzure 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2024-08-01' = {
  parent: pg
  name: 'AllowAzureServices'
  properties: { startIpAddress: '0.0.0.0', endIpAddress: '0.0.0.0' }
}

resource pgAdminIps 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2024-08-01' = [for ip in adminIpAddresses: {
  parent: pg
  name: 'admin-${replace(ip, '.', '-')}'
  properties: { startIpAddress: ip, endIpAddress: ip }
}]

resource logWs 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: 'log-database-assistant-${env}'
}

resource pgDiag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: pg
  name: 'to-log-analytics'
  properties: {
    workspaceId: base.outputs.logAnalyticsWorkspaceId
    logs: [{ category: 'PostgreSQLLogs', enabled: true }]
    metrics: [{ category: 'AllMetrics', enabled: true }]
  }
}

// ---------- revisión semanal de rendimiento ----------
module perfJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'perf-job'
  params: {
    name: 'database'
    env: env
    job: 'perf'
    location: location
    logAnalyticsWorkspaceName: logWs.name
    acrName: acr.name
    image: '${acr.properties.loginServer}/database-assistant:${imageTag}'
    identityResourceId: resourceId('Microsoft.ManagedIdentity/userAssignedIdentities', dbAgentUser)
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'db_agent', 'performance_review', '{"top": 20}']
    cron: '0 5 * * 1'
    environmentVariables: [
      { name: 'AGENT_CLOUD', value: 'azure' }
      { name: 'AZURE_CLIENT_ID', value: base.outputs.agentIdentityClientId }
      { name: 'FOUNDRY_PROJECT_ENDPOINT', value: base.outputs.foundryProjectEndpoint }
      { name: 'AGENT_MODEL_ID', value: 'principal' }
      { name: 'AGENT_FAST_MODEL_ID', value: 'rapido' }
      { name: 'AZURE_STORAGE_ACCOUNT_URL', value: base.outputs.storageAccountUrl }
      { name: 'AGENT_CONTAINER', value: base.outputs.storageContainer }
      { name: 'AGENT_DB', value: 'azure' }
      { name: 'DB_HOST', value: pg.properties.fullyQualifiedDomainName }
      { name: 'DB_NAME', value: dbName }
      { name: 'DB_USER', value: dbAgentUser }
    ]
  }
}

output dbHost string = pg.properties.fullyQualifiedDomainName
output dbAgentUser string = dbAgentUser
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
