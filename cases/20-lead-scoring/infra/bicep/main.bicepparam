using 'main.bicep'

param env = 'dev'

// Consulte formato, nombre y versión vigentes en el portal de Foundry > Catálogo de modelos.
param modelDeployments = [
  {
    name: 'principal'
    format: '<proveedor, ej. OpenAI o Anthropic>'
    model: '<modelo-principal>'
    version: '<version>'
    sku: 'GlobalStandard'
    capacity: 50
  }
  {
    name: 'rapido'
    format: '<proveedor>'
    model: '<modelo-rapido>'
    version: '<version>'
  }
]

// Acceso de usuarios (docs/identidad.md): grupos de seguridad de Entra ID
// param invokerGroupObjectIds = ['<id-de-objeto-del-grupo>']
// param invokerReadPrefixes = ['<prefijo-de-salidas>/']

// Integraciones del caso 20 (README, fase 1)
// param crmProvider = 'dynamics'
// param dynamicsUrl = 'https://<org>.crm.dynamics.com'
// param enrichmentProvider = 'http'
// param enrichmentUrl = 'https://<proveedor>/v1/companies'
// param alertWebhookUrl = '<webhook>'
