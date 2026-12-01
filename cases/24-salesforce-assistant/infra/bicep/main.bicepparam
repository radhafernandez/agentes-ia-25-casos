using 'main.bicep'

param env = 'dev'
param sfLoginUrl = 'https://<dominio>.my.salesforce.com'
param sfClientId = '<consumer-key-de-la-external-client-app>'
// Segunda fase: <gatewayUrl>/api/salesforce/callback (salida del primer despliegue)
param sfRedirectUri = ''
param entraTenantId = '<id-del-inquilino>'
param entraAudience = 'api://<host-del-gateway>/<client-id-de-la-app>,<client-id-de-la-app>'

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
// param invokerReadPrefixes = ['sf/hygiene/']  // gerentes que leen los informes de higiene
