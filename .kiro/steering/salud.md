---
inclusion: fileMatch
fileMatchPattern: ["cases/15-*/**", "cases/16-*/**", "cases/17-*/**", "cases/18-*/**"]
---

# Casos con datos de salud (15 a 18)

- Nada de datos reales de pacientes en el repositorio, en pruebas, en prompts de ejemplo ni en el chat del asistente. Use `sample_data/`.
- La firma clínica y la confirmación de resultados las hace el médico con `scripts/clinician.py` y su identidad; el Practitioner sale de `config/profesionales.json`. Ningún cambio puede mover esas funciones a `TOOLS`, `ADK_TOOLS` o `ACTIONS`.
- `FHIR_SOURCE` es obligatorio en la nube; el cliente FHIR local solo corre con `AGENT_CLOUD=local`.
- Solo modelos y regiones cubiertos por el acuerdo de datos de salud del cliente (BAA o equivalente); no agregue servicios que no estén en ese alcance sin anotarlo en el README.
- Los hallazgos críticos bloquean la firma hasta que el médico los corrige y confirma.
