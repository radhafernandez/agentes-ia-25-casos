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

// Administrador de Entra de PostgreSQL: az ad signed-in-user show --query "{upn:userPrincipalName,id:id}"
param dbAdminPrincipalName = 'dba@empresa.com'
param dbAdminObjectId = '00000000-0000-0000-0000-000000000000'
param adminIpAddresses = []

// Acceso de usuarios (docs/identidad.md): grupos de seguridad de Entra ID
// param invokerGroupObjectIds = ['<id-de-objeto-del-grupo>']
// param invokerReadPrefixes = ['<prefijo-de-salidas>/']
