"""Datos de ejemplo + modelo grabado (replay) con errores realistas que el código debe detectar o corregir."""

import json
import re
import shutil
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"

OUTLINE = {
    "title": "Recuperarse del ransomware en menos de una hora",
    "angle": "La diferencia entre perder un día y perder 45 minutos es una copia inmutable probada",
    "sections": [
        {"heading": "El problema", "points": [{"text": "Muchas pymes no prueban sus respaldos", "source_ids": ["{S62}"]}]},
        {"heading": "Caso Clínica Esperanza", "points": [{"text": "Restauró en 45 minutos", "source_ids": ["S2", "S99"]}]},
        {"heading": "Cómo funciona", "points": [{"text": "Copias inmutables", "source_ids": ["S7"]}]},
        {"heading": "Siguiente paso", "points": [{"text": "Demostración", "source_ids": []}]},
    ],
}

DRAFT_1 = """## Un ataque no tiene por qué detener su negocio

El ransomware cifra los datos y exige un rescate, y el 90 % de las empresas atacadas nunca recupera toda su información.
Según nuestra encuesta, el 62 % de las pymes no ha probado la restauración de sus respaldos en los últimos 12 meses [{S62}].

## Cómo lo resolvió Clínica Esperanza

Clínica Esperanza restauró su servidor desde una copia inmutable en 45 minutos [S2]. Antes, su última recuperación había tomado 8 horas [S2].

## Qué hace diferente a Nube Clara Respaldo

Las copias se hacen cada 15 minutos y se conservan durante 60 días [S5].
Con Nube Clara Respaldo su empresa es 100 % seguro frente a cualquier ataque — y sin complicaciones.
Si tienes dudas, escríbanos un e-mail y nuestro equipo de especialistas en continuidad del negocio le ayudará a diseñar el plan de recuperación que su empresa necesita para seguir operando.

## Dé el siguiente paso

Agende una demostración de 30 minutos con nuestro equipo.
"""

DRAFT_2 = """## Un ataque no tiene por qué detener su negocio

El ransomware cifra los datos y exige un rescate. El 62 % de las pymes no ha probado la restauración de sus respaldos en los últimos 12 meses [{S62}].

## Cómo lo resolvió Clínica Esperanza

Clínica Esperanza restauró su servidor desde una copia inmutable en 45 minutos [S2]. Antes, su última recuperación había tomado 8 horas [S2].

## Qué hace diferente a Nube Clara Respaldo

Nube Clara Respaldo copia sus servidores cada 15 minutos [S4]. Las copias se conservan durante 90 días [S5].
Ninguna solución elimina todo el riesgo, pero una copia inmutable durante 30 días reduce el impacto de un ataque [S7].
Nube Clara Respaldo restaura cualquier servidor en menos de una hora [S8].
Si tiene dudas, escríbanos un e-mail. Nuestro equipo le ayudará a diseñar su plan de recuperación.

## Dé el siguiente paso

Agende una demostración de 30 minutos con nuestro equipo.
"""

EDITED = DRAFT_2.replace("Nube Clara Respaldo restaura cualquier servidor en menos de una hora [S8].",
                         "En el plan Empresarial, Nube Clara Respaldo restaura un servidor de hasta 500 GB en menos de una hora [S8].")

CHANNELS_1 = {
    "linkedin": "Un ataque de ransomware no tiene por qué detener su negocio. Clínica Esperanza volvió a operar en 45 minutos. #Continuidad",
    "x_thread": ["El 62 % de las pymes no ha probado sus respaldos.", "Con copias inmutables, el 70 % de los ataques se neutraliza. " + "x" * 260],
    "instagram": "no pedido", "email_subject": "Recupérese del ransomware en menos de una hora", "email_preheader": "El caso de Clínica Esperanza",
    "email_body": "Clínica Esperanza restauró su servidor en 45 minutos. Agende una demostración de 30 minutos.",
}
CHANNELS_2 = {**CHANNELS_1, "x_thread": ["El 62 % de las pymes no ha probado sus respaldos.", "Clínica Esperanza restauró su servidor en 45 minutos."]}


def _sid(user: str) -> str:
    """El id del pasaje de la encuesta (62 %) depende del orden de recuperación: se toma del prompt como haría un modelo."""
    return re.search(r"\[(S\d+)\][^\n]*62 %", user).group(1)


def make_llm():
    llm = FakeProvider()
    llm.on_json("Outline", lambda s, u: json.loads(json.dumps(OUTLINE).replace("{S62}", _sid(u))))
    drafts = iter([DRAFT_1, DRAFT_2])
    llm.on_json("Draft", lambda s, u: {"title": OUTLINE["title"], "body_markdown": next(drafts).replace("{S62}", _sid(u))})

    def review(system, user):
        items = json.loads(user)
        out = []
        for it in items:
            src = next(iter(it["fuentes"].values()))
            ok = "cualquier servidor" not in it["afirmacion"]
            out.append({"index": it["index"], "supported": ok, "quote": src.split(". ")[0] if ok else "",
                        "reason": "" if ok else "el pasaje limita la restauración a servidores de hasta 500 GB en el plan Empresarial"})
        return {"verdicts": out}

    llm.on_json("ClaimReview", review)
    chans = iter([CHANNELS_1, CHANNELS_2])
    llm.on_json("ChannelSet", lambda s, u: next(chans))
    return llm


@pytest.fixture
def store(tmp_path, monkeypatch):
    for v in ("PUBLISH_TARGET", "WP_CREDENTIALS", "AGENT_REVIEW_MODEL_ID"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("AGENT_CLOUD", "local")
    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    return LocalStore(tmp_path)
