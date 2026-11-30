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
param crawlerUserAgent = 'MiEmpresaCI/1.0 (inteligencia@miempresa.com)'
param secUserAgent = 'Mi Empresa datos@miempresa.com'

// Acceso de usuarios (docs/identidad.md): grupos de seguridad de Entra ID
// param invokerGroupObjectIds = ['<id-de-objeto-del-grupo>']
// param invokerReadPrefixes = ['<prefijo-de-salidas>/']
