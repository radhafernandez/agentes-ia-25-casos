// Caso 15 en Azure con Bicep: base común + Container Registry + Azure Health Data Services (FHIR R4) + OCR + job nocturno.
// Despliegue:
//   az group create -n rg-patient-reports-dev -l eastus2
//   az deployment group create -g rg-patient-reports-dev -f main.bicep -p main.bicepparam

@allowed(['dev', 'staging', 'prod'])
param env string = 'dev'
param location string = resourceGroup().location
@description('Acceso de red público a Foundry, Key Vault, Storage y Container Registry. En prod use false con Private Endpoints (el registro pasa a SKU Premium).')
param publicNetworkAccess bool = true
@description('Implementaciones de modelos en Foundry; ver main.bicepparam')
param modelDeployments array
param imageTag string = 'v1'
@description('IDs FHIR de los profesionales cuya agenda recibe resumen previo cada noche')
param previsitPractitioners array = ['dr-medina']

module base '../../../../platform/infra/bicep/agent-base.bicep' = {
  name: 'agent-base'
  params: {
    name: 'patient-reports'
    env: env
    location: location
    modelDeployments: modelDeployments
    publicNetworkAccess: publicNetworkAccess
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  // checkov:skip=CKV_AZURE_163:el SKU es Standard o Premium según publicNetworkAccess (checkov no evalúa la condición); el escaneo de imágenes se activa con Defender for Containers
  name: 'acr${replace('patient-reports-${env}', '-', '')}${take(uniqueString(resourceGroup().id), 6)}'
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

// OCR: Document Intelligence de la cuenta AIServices (nombre calculado igual que en agent-base.bicep)
resource foundryAccount 'Microsoft.CognitiveServices/accounts@2025-06-01' existing = {
  name: 'aif-patient-reports-${env}'
  dependsOn: [base]
}

var cognitiveServicesUserRole = 'a97b65f3-24c7-4388-baec-2e87135dc908'

resource agentDocIntel 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: foundryAccount
  name: guid(foundryAccount.id, 'agent', cognitiveServicesUserRole)
  properties: {
    principalId: base.outputs.agentIdentityPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', cognitiveServicesUserRole)
  }
}

// ---------- Azure Health Data Services (FHIR R4) ----------
var hdsWorkspace = 'hds${take(replace('patientreports${env}', '-', ''), 20)}'
var fhirName = 'fhir${env}'
var fhirBaseUrl = 'https://${hdsWorkspace}-${fhirName}.fhir.azurehealthcareapis.com'

resource hds 'Microsoft.HealthcareApis/workspaces@2024-03-31' = {
  name: hdsWorkspace
  location: location
}

resource fhir 'Microsoft.HealthcareApis/workspaces/fhirservices@2024-03-31' = {
  parent: hds
  name: fhirName
  location: location
  kind: 'fhir-R4'
  identity: { type: 'SystemAssigned' }
  properties: {
    authenticationConfiguration: {
      authority: '${environment().authentication.loginEndpoint}${subscription().tenantId}'
      audience: fhirBaseUrl
      smartProxyEnabled: false
    }
  }
}

var fhirDataContributor = '5a1fc7df-4bf1-4951-a576-89034ee01acd'

resource agentFhir 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: fhir
  name: guid(fhir.id, 'agent', fhirDataContributor)
  properties: {
    principalId: base.outputs.agentIdentityPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', fhirDataContributor)
  }
}

resource fhirDiag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: fhir
  name: 'to-log-analytics'
  properties: {
    workspaceId: base.outputs.logAnalyticsWorkspaceId
    logs: [{ category: 'AuditLogs', enabled: true }]
    metrics: [{ category: 'AllMetrics', enabled: true }]
  }
}

// ---------- resúmenes previos a consulta (23:00 UTC) ----------
module previsitJob '../../../../platform/infra/bicep/agent-job.bicep' = {
  name: 'previsit-job'
  params: {
    name: 'reports'
    env: env
    job: 'previsit'
    location: location
    logAnalyticsWorkspaceName: 'log-patient-reports-${env}'
    acrName: acr.name
    image: '${acr.properties.loginServer}/patient-reports:${imageTag}'
    identityResourceId: resourceId('Microsoft.ManagedIdentity/userAssignedIdentities', 'id-patient-reports-${env}')
    identityPrincipalId: base.outputs.agentIdentityPrincipalId
    command: ['python', '-m', 'agentkit.jobs', 'report_agent', 'previsit_batch', string({ practitioner_ids: previsitPractitioners })]
    cron: '0 23 * * *'
    environmentVariables: [
      { name: 'AGENT_CLOUD', value: 'azure' }
      { name: 'AZURE_CLIENT_ID', value: base.outputs.agentIdentityClientId }
      { name: 'FOUNDRY_PROJECT_ENDPOINT', value: base.outputs.foundryProjectEndpoint }
      { name: 'AGENT_MODEL_ID', value: 'principal' }
      { name: 'AGENT_FAST_MODEL_ID', value: 'rapido' }
      { name: 'AZURE_STORAGE_ACCOUNT_URL', value: base.outputs.storageAccountUrl }
      { name: 'AGENT_CONTAINER', value: base.outputs.storageContainer }
      { name: 'FHIR_SOURCE', value: 'azure' }
      { name: 'FHIR_BASE_URL', value: fhirBaseUrl }
      { name: 'AGENT_OCR', value: 'docintel' }
      { name: 'DOCINTEL_ENDPOINT', value: foundryAccount.properties.endpoint }
    ]
  }
}

output fhirBaseUrl string = fhirBaseUrl
output docIntelEndpoint string = foundryAccount.properties.endpoint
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

// Rol clínico (docs/identidad.md): el médico usa scripts/clinician.py con su cuenta para firmar o rechazar reportes y confirmar laboratorios. La firma no es
// herramienta ni acción del agente. Cargue config/profesionales.json (identidad -> Practitioner) como administrador.
@description('Grupos de Entra ID del equipo clínico que firma')
param clinicianGroupObjectIds array = []

module clinicianStorage '../../../../platform/infra/bicep/blob-conditional-role.bicep' = if (!empty(clinicianGroupObjectIds)) {
  name: 'clinician-storage'
  params: {
    storageAccountName: base.outputs.storageAccountName
    containerName: base.outputs.storageContainer
    groupObjectIds: clinicianGroupObjectIds
    purpose: 'clinician'
    condition: '((!(ActionMatches{\'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read\'} AND NOT SubOperationMatches{\'Blob.List\'})) OR (@Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith \'reports/\' OR @Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringEquals \'config/profesionales.json\')) AND ((!(ActionMatches{\'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/write\'}) AND !(ActionMatches{\'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/add/action\'}) AND !(ActionMatches{\'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/delete\'})) OR (@Resource[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:path] StringStartsWith \'reports/\')) AND ((!(ActionMatches{\'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read\'} AND SubOperationMatches{\'Blob.List\'})) OR (@Request[Microsoft.Storage/storageAccounts/blobServices/containers/blobs:prefix] StringStartsWith \'reports/\'))'
  }
}

var fhirDataWriter = '3f88fce4-5892-4214-ae73-ba5294559913'

resource clinicianFhir 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for g in clinicianGroupObjectIds: {
  scope: fhir
  name: guid(fhir.id, g, fhirDataWriter)
  properties: {
    principalId: g
    principalType: 'Group'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', fhirDataWriter)
  }
}]
