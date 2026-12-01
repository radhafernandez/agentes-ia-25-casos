---
inclusion: always
---

# Estructura

```
platform/agentkit/          librería común (src/agentkit, tests)
platform/infra/             módulos Terraform por nube, identidad (Entra ID), construct CDK, módulos Bicep
cases/NN-nombre/
  src/<paquete>/app.py      contrato del runtime y acciones
  src/<paquete>/runtimes/   aws_agentcore.py, gcp_agent_engine.py, azure_foundry.py
  src/<paquete>/*.py        lógica del caso (verificadores, adaptadores, render de Word y Excel)
  prompts/*.md              prompts (nunca dentro del código)
  scripts/                  decisiones de personas con su identidad, cargas, ciclo local
  tests/, evals/            pruebas y golden set (golden_set.jsonl lo arma el cliente para eval-live)
  sample_data/              datos ficticios para correr en local
  infra/terraform/{aws,gcp,azure}/  main.tf, access.tf, jobs.tf y archivos por rol (owner.tf, clinician.tf, ...)
  infra/cdk/app.py, infra/bicep/main.bicep
  Dockerfile.aws, Dockerfile.azure, requirements-<nube>.txt, Makefile, README.md
docs/                       identidad, seguridad de la IaC, despliegue con CI/CD, Kiro
tools/check_case.py         controles entre archivos que corre el CI
.kiro/                      steering, specs por caso y hooks (solo los lee Kiro)
```

Convenciones:
- Un rol de persona nuevo es un archivo `<rol>.tf` por nube con su equivalente en CDK y Bicep, un script `scripts/<rol>.py` con `agentkit.whoami`, una fila en "Acceso de usuarios" del README y una mención en `docs/identidad.md`.
- Un lote programado nuevo es una función `run_<lote>` en `ACTIONS`, una herramienta con nombre propio en `ADK_TOOLS` y su tarea en `jobs.tf` de cada nube.
- Nombres de archivo y de recursos en español cuando describen el dominio, en inglés cuando son convención de la plataforma.
