"""Carga de prompts versionados en archivos Markdown.

Busca la carpeta prompts/ junto al paquete (empaquetado para Agent Engine), en la raíz del
caso (desarrollo y contenedores) o en el directorio actual. Soporta variables {nombre}.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=32)
def prompts_dir(package_file: str) -> Path:
    here = Path(package_file).resolve()
    for candidate in (here.parent / "prompts", here.parent.parent / "prompts", here.parents[2] / "prompts", Path.cwd() / "prompts"):
        if candidate.is_dir():
            return candidate
    raise FileNotFoundError("No se encontró la carpeta prompts/ del caso")


def load(package_file: str, name: str, **variables: str) -> str:
    text = (prompts_dir(package_file) / f"{name}.md").read_text(encoding="utf-8")
    for key, value in variables.items():
        text = text.replace("{" + key + "}", str(value))
    return text
