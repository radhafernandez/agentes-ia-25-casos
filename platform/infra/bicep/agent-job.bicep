// Ejecución programada: Azure Container Apps Job con la imagen del agente y su identidad administrada.
// command típico: ['python', '-m', 'agentkit.jobs', '<paquete>', '<acción>']

param name string
param env string
param job string
param location string = resourceGroup().location
@description('Nombre del espacio de Log Analytics (mismo grupo de recursos)')
param logAnalyticsWorkspaceName string
param acrName string
param image string
@description('Id de recurso de la identidad administrada del agente (debe conocerse al inicio del despliegue)')
param identityResourceId string
param identityPrincipalId string
param command array
@description('Lista de objetos { name, value }')
param environmentVariables array
@description('Cron en UTC')
param cron string
param timeoutSeconds int = 1800
@description('Id de un entorno de Container Apps existente; vacío para crearlo')
param environmentId string = ''
@description('false en el segundo trabajo del caso (AcrPull ya asignado)')
param createAcrPull bool = true

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: logAnalyticsWorkspaceName
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: acrName
}

resource cae 'Microsoft.App/managedEnvironments@2024-03-01' = if (empty(environmentId)) {
  name: 'cae-${name}-${env}'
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
}

var acrPullRole = '7f951dda-4ed3-4680-a7ca-43fe172d538d'

resource acrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (createAcrPull) {
  scope: acr
  name: guid(acr.id, identityResourceId, acrPullRole)
  properties: {
    principalId: identityPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPullRole)
  }
}

resource jobResource 'Microsoft.App/jobs@2024-03-01' = {
  name: take('job-${name}-${job}-${env}', 32)
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identityResourceId}': {} }
  }
  properties: {
    environmentId: empty(environmentId) ? cae.id : environmentId
    configuration: {
      triggerType: 'Schedule'
      replicaTimeout: timeoutSeconds
      replicaRetryLimit: 1
      scheduleTriggerConfig: { cronExpression: cron, parallelism: 1, replicaCompletionCount: 1 }
      registries: [{ server: acr.properties.loginServer, identity: identityResourceId }]
    }
    template: {
      containers: [
        {
          name: 'job'
          image: image
          command: command
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: environmentVariables
        }
      ]
    }
  }
  dependsOn: [acrPull]
}

output jobName string = jobResource.name
output environmentId string = empty(environmentId) ? cae.id : environmentId
