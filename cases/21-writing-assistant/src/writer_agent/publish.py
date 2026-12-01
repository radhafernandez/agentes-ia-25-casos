"""Publicación en el CMS: WordPress (agentkit.cms, compartido con el caso 23) o exportación local.

Por defecto la entrada se crea como borrador: la publica el editor en WordPress. Con status=future y date se programa
(solo si la pieza está aprobada).
"""

from __future__ import annotations

import os

from agentkit.cms import wordpress

__all__ = ["target", "wordpress"]


def target() -> str:
    return os.getenv("PUBLISH_TARGET", "local")
