using 'main.bicep'

param env = 'dev'
param snowflakeAccount = '<org>-<cuenta>'
param entraTenantId = '<id-del-inquilino>'
// Application ID URI del recurso de Snowflake en Entra ID (snowflake/README.md, sección 2)
param snowflakeAppIdUri = 'api://<recurso-snowflake>'
// param secretOfficerObjectIds = ['<id-de-objeto-de-quien-carga-las-url-de-teams>']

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

// Acceso al runtime (docs/identidad.md): grupos de BI y operaciones comerciales
// param invokerGroupObjectIds = ['<id-de-objeto-del-grupo>']
// param invokerReadPrefixes = ['snow/weekly/', 'snow/reports/']  // BI y operaciones comerciales
