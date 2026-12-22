// Caso 22 en Azure con Bicep. Equivale a infra/terraform/azure: base común, Container Registry, sitio estático
// (cuenta de almacenamiento + Azure Front Door con WAF y encabezados de seguridad), escritura del agente en $web,
// ciclo diario y monitoreo semanal (Container Apps Jobs) y rol del dueño editorial.
// Despliegue:
//   az group create -n rg-programmatic-seo-dev -l eastus2
//   az deployment group create -g rg-programmatic-seo-dev -f main.bicep -p main.bicepparam
// El sitio web estático es una propiedad del plano de datos: actívelo después con el comando de la salida
// enableStaticWebsite (README, fase 2).

@allowed(['dev', 'staging', 'prod'])
param env string = 'dev'
param location string = resourceGroup().location
@description('Acceso de red público a Foundry, Key Vault, Storage y Container Registry. En prod use false con Private Endpoints (el registro pasa a SKU Premium).')
param publicNetworkAccess bool = true
@description('Implementaciones de modelos en Foundry; ver main.bicepparam')
param modelDeployments array
param imageTag string = 'v1'
@description('Dominio del sitio (ej. www.portal.example); vacío: dominio *.azurefd.net')
param siteDomain string = ''
@description('Propiedad de Search Console; vacío: CSV en seo/data/search_console.csv')
param gscSiteUrl string = ''

module base '../../../../platform/infra/bicep/agent-base.bicep' = {
  name: 'agent-base'
  params: {
    name: 'programmatic-seo'
    env: env
    location: location
    modelDeployments: modelDeployments
    publicNetworkAccess: publicNetworkAccess
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  // checkov:skip=CKV_AZURE_163:el SKU es Standard o Premium según publicNetworkAccess (checkov no evalúa la condición); el escaneo de imágenes se activa con Defender for Containers
  name: 'acr${replace('programmatic-seo-${env}', '-', '')}${take(uniqueString(resourceGroup().id), 6)}'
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

// ---------- Sitio estático ----------
resource site 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: 'stseo${take(env, 4)}${take(uniqueString(subscription().id), 10)}'
  location: location
  kind: 'StorageV2'
  sku: { name: env == 'prod' ? 'Standard_ZRS' : 'Standard_LRS' }
  properties: {
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    publicNetworkAccess: 'Enabled' // Front Door Standard llega al endpoint público; Premium permite Private Link
  }
}

resource siteBlob 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: site
  name: 'default'
  properties: {
    isVersioningEnabled: true
    deleteRetentionPolicy: { enabled: true, days: 7 }
  }
}

var blobContributor = 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'

resource siteWriter 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: site
  name: guid(site.id, 'agent', blobContributor)
  properties: {
    principalId: base.outputs.agentIdentityPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', blobContributor)
    description: 'El agente escribe el sitio ($web)'
  }
}

var webHost = replace(replace(site.properties.primaryEndpoints.web, 'https://', ''), '/', '')
var csp = 'default-src \'none\'; img-src \'self\' data:; style-src \'self\'; base-uri \'none\'; form-action \'none\'; frame-ancestors \'none\''

resource afd 'Microsoft.Cdn/profiles@2024-02-01' = {
  name: 'afd-programmatic-seo-${env}'
  location: 'global'
  sku: { name: 'Standard_AzureFrontDoor' }
}

resource endpoint 'Microsoft.Cdn/profiles/afdEndpoints@2024-02-01' = {
  parent: afd
  name: 'programmatic-seo-${env}'
  location: 'global'
  properties: { enabledState: 'Enabled' }
}

resource originGroup 'Microsoft.Cdn/profiles/originGroups@2024-02-01' = {
  parent: afd
  name: 'site'
  properties: {
    loadBalancingSettings: { sampleSize: 4, successfulSamplesRequired: 3, additionalLatencyInMilliseconds: 50 }
    healthProbeSettings: { probePath: '/robots.txt', probeRequestType: 'HEAD', probeProtocol: 'Https', probeIntervalInSeconds: 120 }
  }
}

resource origin 'Microsoft.Cdn/profiles/originGroups/origins@2024-02-01' = {
  parent: originGroup
  name: 'web'
  properties: {
    hostName: webHost
    originHostHeader: webHost
    httpPort: 80
    httpsPort: 443
    enforceCertificateNameCheck: true
    enabledState: 'Enabled'
  }
}

resource ruleSet 'Microsoft.Cdn/profiles/ruleSets@2024-02-01' = {
  parent: afd
  name: 'seguridad'
}

resource headersRule 'Microsoft.Cdn/profiles/ruleSets/rules@2024-02-01' = {
  parent: ruleSet
  name: 'encabezados'
  properties: {
    order: 1
    conditions: []
    actions: [
      { name: 'ModifyResponseHeader', parameters: { typeName: 'DeliveryRuleHeaderActionParameters', headerAction: 'Overwrite', headerName: 'Strict-Transport-Security', value: 'max-age=31536000; includeSubDomains' } }
      { name: 'ModifyResponseHeader', parameters: { typeName: 'DeliveryRuleHeaderActionParameters', headerAction: 'Overwrite', headerName: 'X-Content-Type-Options', value: 'nosniff' } }
      { name: 'ModifyResponseHeader', parameters: { typeName: 'DeliveryRuleHeaderActionParameters', headerAction: 'Overwrite', headerName: 'X-Frame-Options', value: 'DENY' } }
      { name: 'ModifyResponseHeader', parameters: { typeName: 'DeliveryRuleHeaderActionParameters', headerAction: 'Overwrite', headerName: 'Content-Security-Policy', value: csp } }
    ]
  }
}

resource customDomain 'Microsoft.Cdn/profiles/customDomains@2024-02-01' = if (!empty(siteDomain)) {
  parent: afd
  name: empty(siteDomain) ? 'sin-dominio' : replace(siteDomain, '.', '-')
  properties: {
    hostName: siteDomain
    tlsSettings: { certificateType: 'ManagedCertificate', minimumTlsVersion: 'TLS12' }
  }
}

resource route 'Microsoft.Cdn/profiles/afdEndpoints/routes@2024-02-01' = {
  parent: endpoint
  name: 'site'
  dependsOn: [origin, headersRule]
  properties: {
    originGroup: { id: originGroup.id }
    ruleSets: [{ id: ruleSet.id }]
    customDomains: empty(siteDomain) ? [] : [{ id: customDomain.id }]
    supportedProtocols: ['Http', 'Https']
    httpsRedirect: 'Enabled'
    forwardingProtocol: 'HttpsOnly'
    patternsToMatch: ['/*']
    linkToDefaultDomain: 'Enabled'
    cacheConfiguration: {
      queryStringCachingBehavior: 'IgnoreQueryString'
      compressionSettings: { isCompressionEnabled: true, contentTypesToCompress: ['text/html', 'application/xml', 'text/plain', 'application/json'] }
    }
  }
}

// WAF: Standard admite reglas personalizadas (las administradas requieren Premium). Límite de tasa por IP.
resource waf 'Microsoft.Network/FrontDoorWebApplicationFirewallPolicies@2024-02-01' = {
  name: 'wafprogrammaticseo${env}'
  location: 'global'
  sku: { name: 'Standard_AzureFrontDoor' }
  properties: {
    policySettings: { enabledState: 'Enabled', mode: 'Prevention' }
    customRules: {
      rules: [
        {
          name: 'limiteportasa'
          priority: 1
          enabledState: 'Enabled'
          ruleType: 'RateLimitRule'
          rateLimitDurationInMinutes: 1
          rateLimitThreshold: 600
          action: 'Block'
          matchConditions: [{ matchVariable: 'RequestMethod', operator: 'Equal', matchValue: ['GET', 'HEAD'] }]
        }
      ]
    }
  }
}

resource securityPolicy 'Microsoft.Cdn/profiles/securityPolicies@2024-02-01' = {
  parent: afd
  name: 'waf'
  properties: {
    parameters: {
      type: 'WebApplicationFirewall'
      wafPolicy: { id: waf.id }
      associations: [
        {
          domains: concat([{ id: endpoint.id }], empty(siteDomain) ? [] : [{ id: customDomain.id }])
          patternsToMatch: ['/*']
        }
      ]
    }
  }
}

// ---------- Tareas programadas (los cron de Container Apps van en UTC: 10:00 = 06:00 en Santo Domingo) ----------
var seoEnv = concat([
  { name: 'SITE_BUCKET', value: '$web' }
  { name: 'SITE_STORAGE_URL', value: site.properties.primaryEndpoints.blob }
  { name: 'GSC_SITE_URL', value: gscSiteUrl }
], empty(gscSiteUrl) ? [] : [
  { name: 'GSC_CREDENTIALS_SECRET_ID', value: 'seo-gsc' }
  { name: 'KEY_VAULT_URI', value: base.outputs.keyVaultUri }
])
var jobEnv = concat([
  { name: 'AGENT_CLOUD', value: 'azure' }
  { name: 'AGENT_ENV', value: env }
  { name: 'AZURE_CLIENT_ID', value: base.outputs.agentIdentityClientId }
  { name: 'FOUNDRY_PROJECT_ENDPOINT', value: base.outputs.foundryProjectEndpoint }
  { name: 'AGENT_MODEL_ID', value: 'principal' }
  { name: 'AGENT_FAST_MODEL_ID', value: 'rapido' }
  { name: 'AZURE_STORAGE_ACCOUNT_URL', value: base.outputs.storageAccountUrl }
  { name: 'AGENT_CONTAINER', value: base.outputs.storageContainer }
], seoEnv)
var identityId = resourceId('Microsoft.ManagedIdentity/userAssignedIdentities', 'id-programmatic-seo-${env}')

module dailyJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'daily-job'
  params: {
    name: 'seo'
    env: env
    job: 'daily'
    location: location
    logAnalyticsWorkspaceName: 'log-programmatic-seo-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/programmatic-seo:${imageTag}'
    identityResourceId: identityId
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'seo_agent', 'daily', '{}']
    cron: '0 10 * * *'
    timeoutSeconds: 3600
    environmentVariables: jobEnv
  }
}

module monitorJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'monitor-job'
  params: {
    name: 'seo'
    env: env
    job: 'monitor'
    location: location
    logAnalyticsWorkspaceName: 'log-programmatic-seo-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/programmatic-seo:${imageTag}'
    identityResourceId: identityId
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'seo_agent', 'monitor', '{}']
    cron: '0 11 * * 1'
    environmentVariables: jobEnv
    environmentId: dailyJob.outputs.environmentId
    createAcrPull: false
  }
}

output siteStorageAccount string = site.name
output siteFrontDoorHost string = endpoint.properties.hostName
output enableStaticWebsite string = 'az storage blob service-properties update --account-name ${site.name} --static-website --index-document index.html --404-document 404.html --auth-mode login'
output hostedAgentExtraEnv array = seoEnv
output foundryProjectEndpoint string = base.outputs.foundryProjectEndpoint
output storageAccountUrl string = base.outputs.storageAccountUrl
output storageContainer string = base.outputs.storageContainer
output acrLoginServer string = acr.properties.loginServer

// Acceso de personas (docs/identidad.md): grupos de seguridad de Entra ID
@description('Grupos de Entra ID que pueden usar el agente (Azure AI User en Foundry)')
param invokerGroupObjectIds array = []
@description('Prefijos del contenedor que esos grupos pueden leer; vacío: solo usar el agente')
param invokerReadPrefixes array = []
@description('Grupos de Entra ID del dueño editorial: aprueban lotes y aplican propuestas con scripts/owner.py')
param ownerGroupObjectIds array = []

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

// Dueño editorial: lee seo/ y escribe decisiones (ABAC por ruta del blob y por prefijo de listado)
var blobs = 'Microsoft.Storage/storageAccounts/blobServices/containers/blobs'
var ownerCondition = '((!(ActionMatches{\'${blobs}/read\'} AND NOT SubOperationMatches{\'Blob.List\'})) OR (@Resource[${blobs}:path] StringStartsWith \'seo/\')) AND ((!(ActionMatches{\'${blobs}/read\'} AND SubOperationMatches{\'Blob.List\'})) OR (@Request[${blobs}:prefix] StringStartsWith \'seo/\')) AND ((!(ActionMatches{\'${blobs}/write\'}) AND !(ActionMatches{\'${blobs}/add/action\'}) AND !(ActionMatches{\'${blobs}/delete\'})) OR (@Resource[${blobs}:path] StringStartsWith \'seo/batches/\' OR @Resource[${blobs}:path] StringStartsWith \'seo/pages/\' OR @Resource[${blobs}:path] StringStartsWith \'seo/audit/\'))'

module owner '../../../../platform/infra/bicep/blob-conditional-role.bicep' = if (!empty(ownerGroupObjectIds)) {
  name: 'seo-owner'
  params: {
    storageAccountName: base.outputs.storageAccountName
    containerName: base.outputs.storageContainer
    groupObjectIds: ownerGroupObjectIds
    condition: ownerCondition
    purpose: 'seo-owner'
  }
}
