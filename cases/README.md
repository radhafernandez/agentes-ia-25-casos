# Casos

Cada carpeta sigue la misma estructura: `src/`, `prompts/`, `evals/`, `tests/`, `sample_data/`, `infra/terraform/{aws,gcp,azure}`, `infra/cdk`, `infra/bicep`, `Dockerfile.aws`, `Dockerfile.azure`, `Makefile`, `.env.example` y `README.md` con los pasos de cero a producción.

Cada caso trae además `access.tf` por nube (y su equivalente en CDK y Bicep) para autorizar grupos de Microsoft Entra ID a usar el agente y descargar sus salidas. La federación con Entra ID se configura una vez por organización: ver `docs/identidad.md`.

Cada caso tiene además su spec para Kiro en `.kiro/specs/<NN-nombre>/` (requisitos, diseño y tareas), generado desde el código con `tools/kiro_specs.py`. Ver `docs/kiro.md`.

Los 25 casos están completos en las tres nubes. La última columna marca lo que conviene saber antes de elegir: servicios externos, recursos con costo fijo y datos sensibles. Cada README trae sus secciones de costos y de limpieza.

| # | Caso | Sector | Para tener en cuenta |
| --- | --- | --- | --- |
| 01 | [Investment Memo Generator](01-investment-memo/) | Finanzas |  |
| 02 | [Buy vs. Sell Side Agent](02-buy-sell-agent/) | Finanzas |  |
| 03 | [Due Diligence Assistant](03-due-diligence/) | Finanzas |  |
| 04 | [10-Q/10-K Documents Extraction](04-filings-extraction/) | Finanzas |  |
| 05 | [Competitive Analysis Assistant](05-competitive-analysis/) | Finanzas |  |
| 06 | [Spreadsheet AI Assistant](06-spreadsheet-assistant/) | Finanzas | Recomendado para empezar: solo almacenamiento y el agente |
| 07 | [AI Staffing Assistant](07-staffing-assistant/) | Operaciones |  |
| 08 | [Staff Training Assistant](08-training-assistant/) | Operaciones |  |
| 09 | [Infosec Agent](09-infosec-agent/) | Operaciones |  |
| 10 | [AI Slackbot](10-ai-slackbot/) | Operaciones | Requiere una app de Slack; el gateway queda siempre activo en Google Cloud y Azure |
| 11 | [Customer Support Chatbot](11-support-chatbot/) | Operaciones | El gateway queda siempre activo en Google Cloud y Azure |
| 12 | [RFP Response Assistant](12-rfp-response/) | Operaciones | Recomendado para empezar: almacenamiento, OCR y el agente |
| 13 | [Tender Document Analysis](13-tender-analysis/) | Operaciones | Recomendado para empezar: almacenamiento, OCR y el agente |
| 14 | [Database Assistant for PostgreSQL](14-database-assistant/) | Operaciones | Base de datos PostgreSQL con costo fijo |
| 15 | [Patient Reports](15-patient-reports/) | Salud | Almacén FHIR; datos de salud |
| 16 | [Call Center QA Agent](16-call-center-qa/) | Salud | Datos de salud (audio y transcripción) |
| 17 | [SOAP Notes Generator](17-soap-notes/) | Salud | Almacén FHIR y audio; datos de salud |
| 18 | [Protocol Summarizer](18-protocol-summarizer/) | Salud | Servidor FHIR para la precalificación; datos de salud |
| 19 | [Contract Redlining](19-contract-redlining/) | Salud | Complemento de Word y gateway público |
| 20 | [Lead Scoring Agent](20-lead-scoring/) | Ventas y marketing |  |
| 21 | [AI Writing Assistant](21-writing-assistant/) | Ventas y marketing |  |
| 22 | [Programmatic SEO Tool](22-programmatic-seo/) | Ventas y marketing | Sitio público y CDN con costo fijo |
| 23 | [Video to Blog Post Generator](23-video-to-blog/) | Ventas y marketing |  |
| 24 | [Salesforce Assistant](24-salesforce-assistant/) | Ventas y marketing | Requiere una organización de Salesforce |
| 25 | [AI Sales Assistant for Snowflake](25-snowflake-sales/) | Ventas y marketing | Requiere una cuenta de Snowflake |
