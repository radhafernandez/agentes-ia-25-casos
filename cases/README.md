# Casos

Cada carpeta sigue la misma estructura: `src/`, `prompts/`, `evals/`, `tests/`, `sample_data/`, `infra/terraform/{aws,gcp,azure}`, `infra/cdk`, `infra/bicep`, `Dockerfile.aws`, `Dockerfile.azure`, `Makefile`, `.env.example` y `README.md` con los pasos de cero a producción.

Cada caso trae además `access.tf` por nube (y su equivalente en CDK y Bicep) para autorizar grupos de Microsoft Entra ID a usar el agente y descargar sus salidas. La federación con Entra ID se configura una vez por organización: ver `docs/identidad.md`.

Cada caso tiene además su spec para Kiro en `.kiro/specs/<NN-nombre>/` (requisitos, diseño y tareas), generado desde el código con `tools/kiro_specs.py`. Ver `docs/kiro.md`.

| # | Caso | Sector | Estado |
| --- | --- | --- | --- |
| 01 | [Investment Memo Generator](01-investment-memo/) | Finanzas | Completo |
| 02 | [Buy vs. Sell Side Agent](02-buy-sell-agent/) | Finanzas | Completo |
| 03 | [Due Diligence Assistant](03-due-diligence/) | Finanzas | Completo |
| 04 | [10-Q/10-K Documents Extraction](04-filings-extraction/) | Finanzas | Completo |
| 05 | [Competitive Analysis Assistant](05-competitive-analysis/) | Finanzas | Completo |
| 06 | [Spreadsheet AI Assistant](06-spreadsheet-assistant/) | Finanzas | Completo |
| 07 | [AI Staffing Assistant](07-staffing-assistant/) | Operaciones | Completo |
| 08 | [Staff Training Assistant](08-training-assistant/) | Operaciones | Completo |
| 09 | [Infosec Agent](09-infosec-agent/) | Operaciones | Completo |
| 10 | [AI Slackbot](10-ai-slackbot/) | Operaciones | Completo |
| 11 | [Customer Support Chatbot](11-support-chatbot/) | Operaciones | Completo |
| 12 | [RFP Response Assistant](12-rfp-response/) | Operaciones | Completo |
| 13 | [Tender Document Analysis](13-tender-analysis/) | Operaciones | Completo |
| 14 | [Database Assistant for PostgreSQL](14-database-assistant/) | Operaciones | Completo |
| 15 | [Patient Reports](15-patient-reports/) | Salud | Completo |
| 16 | [Call Center QA Agent](16-call-center-qa/) | Salud | Completo |
| 17 | [SOAP Notes Generator](17-soap-notes/) | Salud | Completo |
| 18 | [Protocol Summarizer](18-protocol-summarizer/) | Salud | Completo |
| 19 | [Contract Redlining](19-contract-redlining/) | Salud | Completo |
| 20 | [Lead Scoring Agent](20-lead-scoring/) | Ventas y marketing | Completo |
| 21 | [AI Writing Assistant](21-writing-assistant/) | Ventas y marketing | Completo |
| 22 | [Programmatic SEO Tool](22-programmatic-seo/) | Ventas y marketing | Completo |
| 23 | [Video to Blog Post Generator](23-video-to-blog/) | Ventas y marketing | Completo |
| 24 | [Salesforce Assistant](24-salesforce-assistant/) | Ventas y marketing | Completo |
| 25 | [AI Sales Assistant for Snowflake](25-snowflake-sales/) | Ventas y marketing | Completo |
