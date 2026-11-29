"""Proveedor falso y determinista para pruebas unitarias y CI sin credenciales.

Se le registran respuestas por nombre de esquema (o una función que recibe el prompt).
Permite probar toda la lógica del caso, los esquemas y el golden set sin llamar a un modelo.
"""

from __future__ import annotations

import json
from collections import defaultdict, deque
from collections.abc import Callable

from pydantic import BaseModel

from .base import LLMProvider

Responder = Callable[[str, str], str | dict | BaseModel]


class FakeProvider(LLMProvider):
    name = "fake"

    def __init__(self):
        self._json: dict[str, deque] = defaultdict(deque)
        self._json_fn: dict[str, Responder] = {}
        self._text: deque = deque()
        self.calls: list[dict] = []

    # Registro de respuestas
    def add_json(self, schema_name: str, payload: dict | BaseModel | str) -> FakeProvider:
        self._json[schema_name].append(payload)
        return self

    def on_json(self, schema_name: str, fn: Responder) -> FakeProvider:
        self._json_fn[schema_name] = fn
        return self

    def add_text(self, text: str) -> FakeProvider:
        self._text.append(text)
        return self

    # Interfaz
    def generate_text(self, system: str, user: str, model_id: str | None = None, max_tokens: int = 4096) -> str:
        self.calls.append({"kind": "text", "system": system, "user": user})
        return self._text.popleft() if self._text else "OK"

    def _generate_json_raw(self, system, user, schema: type[BaseModel], model_id, max_tokens) -> str:
        self.calls.append({"kind": "json", "schema": schema.__name__, "system": system, "user": user})
        name = schema.__name__
        if name in self._json_fn:
            payload = self._json_fn[name](system, user)
        elif self._json[name]:
            payload = self._json[name].popleft()
        else:
            raise KeyError(f"FakeProvider sin respuesta registrada para {name}")
        if isinstance(payload, BaseModel):
            return payload.model_dump_json()
        if isinstance(payload, dict):
            return json.dumps(payload)
        return str(payload)
