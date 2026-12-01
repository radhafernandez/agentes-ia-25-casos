---
inclusion: fileMatch
fileMatchPattern: ["**/*.md"]
---

# Documentación

- Español, voz de practicante, frases cortas y verificables. Sin rayas (use dos puntos, comas o paréntesis) y sin emojis.
- Cada paso del README se puede ejecutar tal como está: comandos completos, salidas de Terraform que existen (`terraform output -raw <salida>`), comandos `make` que existen. `tools/check_case.py` revisa comandos `make` y scripts citados.
- Valores secretos siempre como marcadores y cargados desde archivo; nunca un valor de ejemplo con forma de secreto real.
- Si el cambio altera lo que la guía describe, anótelo en el anexo de la guía ("Diferencias entre la guía y el código").
- El spec del caso (`.kiro/specs/<NN-nombre>/`) se actualiza en el mismo commit que el código.
