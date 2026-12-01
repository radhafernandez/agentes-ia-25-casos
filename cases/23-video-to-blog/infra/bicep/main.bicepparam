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

// Editor y Key Vault editorial
// param editorGroupObjectIds = ['<id-de-objeto-del-grupo-editorial>']
// param secretOfficerObjectIds = ['<id-de-objeto-de-quien-carga-la-credencial>']
