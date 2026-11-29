"""agentkit: base común de los 25 casos de agentes de IA.

Módulos:
- config: configuración por variables de entorno (nube, modelo, región).
- providers: acceso a modelos en Bedrock, Vertex AI/Gemini y Microsoft Foundry, más un proveedor falso para pruebas.
- storage: almacenamiento de objetos en S3, Cloud Storage, Azure Blob o disco local.
- citations: modelo de citas y verificador de cifras y textos contra la fuente.
- guardrails: tratamiento de contenido no confiable y redacción de datos personales.
- telemetry: trazas OpenTelemetry por paso del agente.
- evals: ejecución del golden set con umbrales como compuerta de CI.
- hitl: modelo de solicitudes de aprobación humana.
"""

from .config import Settings, get_settings
from .providers import LLMProvider, get_provider

__all__ = ["Settings", "get_settings", "LLMProvider", "get_provider"]
__version__ = "1.0.0"
