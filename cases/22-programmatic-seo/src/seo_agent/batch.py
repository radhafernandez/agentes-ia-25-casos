"""Generación por lotes (costo por página): exporta las solicitudes en el formato de cada nube e importa resultados.

- AWS Bedrock Batch Inference: JSONL con recordId y modelInput (cuerpo de Messages de Anthropic).
- Google Cloud (Gemini batch en Agent Platform): JSONL con request; la salida repite la solicitud, y el id de página
  viaja en el texto del usuario (PAGE_ID: <slug>) para emparejar.
- Azure (Foundry Batch, formato OpenAI): JSONL con custom_id, method, url y body.
Los resultados importados pasan por los mismos controles que la generación en línea.
"""

from __future__ import annotations

import json
import re

_PAGE = re.compile(r"PAGE_ID: ([a-z0-9-]+)")


def export(cloud: str, items: list[tuple[str, str, str]], model: str, max_tokens: int = 900) -> str:
    """items: (slug, system, user) -> texto JSONL."""
    lines = []
    for slug, system, user in items:
        user = f"PAGE_ID: {slug}\n{user}\nResponde solo con un JSON con las claves intro y market_summary."
        if cloud == "aws":
            rec = {"recordId": slug, "modelInput": {"anthropic_version": "bedrock-2023-05-31", "max_tokens": max_tokens,
                                                                      "system": system, "messages": [{"role": "user", "content": user}]}}
        elif cloud == "gcp":
            rec = {"request": {"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": user}]}],
                               "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": max_tokens}}}
        elif cloud == "azure":
            rec = {"custom_id": slug, "method": "POST", "url": "/chat/completions",
                   "body": {"model": model, "max_tokens": max_tokens, "response_format": {"type": "json_object"},
                            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}}
        else:
            raise ValueError("nube inválida: aws, gcp o azure")
        lines.append(json.dumps(rec, ensure_ascii=False))
    return "\n".join(lines) + "\n"


def _json_in(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0)) if m else {}


def parse(cloud: str, jsonl: str) -> dict[str, dict]:
    """Salida del lote -> {slug: {"intro", "market_summary"}}; las líneas con error se omiten."""
    out = {}
    for line in jsonl.splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        try:
            if cloud == "aws":
                slug = rec["recordId"]
                text = "".join(c.get("text", "") for c in rec["modelOutput"]["content"])
            elif cloud == "gcp":
                user = rec["request"]["contents"][0]["parts"][0]["text"]
                slug = _PAGE.search(user).group(1)
                text = rec["response"]["candidates"][0]["content"]["parts"][0]["text"]
            else:
                slug = rec["custom_id"]
                text = rec["response"]["body"]["choices"][0]["message"]["content"]
            blocks = _json_in(text)
            if {"intro", "market_summary"} <= set(blocks):
                out[slug] = {"intro": blocks["intro"], "market_summary": blocks["market_summary"]}
        except (KeyError, IndexError, AttributeError, ValueError):
            continue
    return out
