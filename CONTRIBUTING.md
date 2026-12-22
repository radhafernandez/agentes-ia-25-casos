# Cómo contribuir

Gracias por su interés. Este repositorio acompaña la *Guía técnica de implementación: 25 casos de uso de agentes de IA*, así que los cambios deben respetar las reglas de `AGENTS.md`: decisiones con impacto tomadas por una persona con su identidad, cálculos en código, contenido externo tratado como no confiable, secretos solo en el gestor de cada nube y paridad entre AWS, Google Cloud y Azure.

## Qué es bienvenido

- Correcciones de errores en el código, la infraestructura o los pasos de un README.
- Mejoras de seguridad o de costo con su justificación.
- Reportes de despliegue con la plantilla «Error al desplegar».

## Antes de abrir un pull request

Desde la carpeta del caso:

```bash
make test
make eval
python ../../tools/check_case.py .
```

Si cambió infraestructura, ejecute `terraform fmt -recursive` y `terraform validate` en cada nube que tocó. El CI corre además checkov, gitleaks, `cdk synth`, `az bicep build` y `tools/kiro_specs.py --check`.

Un cambio de comportamiento o de permisos se refleja en las tres nubes y en las dos herramientas de IaC, o el README explica por qué no aplica. La documentación del caso se actualiza en el mismo pull request.

## Lo que no se acepta

- Valores de secretos, credenciales o datos reales en el código, las pruebas o los ejemplos.
- Acciones con impacto (aprobar, publicar, enviar, pagar) ejecutadas por el agente sin una persona.
