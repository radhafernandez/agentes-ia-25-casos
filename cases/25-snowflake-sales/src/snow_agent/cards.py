"""Tarjetas adaptativas (Teams, Outlook, Copilot Studio). Las acciones usan Action.Execute contra /api/card-action."""

from __future__ import annotations

SCHEMA = "http://adaptivecards.io/schemas/adaptive-card.json"


def _card(body: list, actions: list | None = None) -> dict:
    return {"type": "AdaptiveCard", "$schema": SCHEMA, "version": "1.5", "body": body, "actions": actions or []}


def _table(t: dict, max_rows: int = 10) -> list:
    if not t["columns"]:
        return []
    cols = t["columns"][:6]
    rows = [{"type": "TableRow", "cells": [{"type": "TableCell", "items": [{"type": "TextBlock", "text": c.replace("_", " "), "weight": "Bolder", "wrap": True}]} for c in cols]}]
    for r in t["rows"][:max_rows]:
        rows.append({"type": "TableRow", "cells": [{"type": "TableCell", "items": [{"type": "TextBlock", "text": "" if v is None else str(v), "wrap": True}]}
                                                    for v in r[:6]]})
    return [{"type": "Table", "columns": [{"width": 1} for _ in cols], "rows": rows, "firstRowAsHeaders": True}]


def answer_card(out: dict, question: str, channels: list[str]) -> dict:
    body = [{"type": "TextBlock", "text": question, "weight": "Bolder", "wrap": True},
            {"type": "TextBlock", "text": out["answer"] or "(sin texto)", "wrap": True}]
    if not out["verified"]:
        body.append({"type": "TextBlock", "color": "Attention", "wrap": True,
                     "text": "Revise: estas cifras no están en los resultados de la consulta: " + ", ".join(out["unverified_numbers"]) + ". Use la tabla."})
    for t in out["tables"][:1]:
        body += _table(t)
    if out["citations"]:
        body.append({"type": "TextBlock", "isSubtle": True, "wrap": True, "text": "Fuentes: " + "; ".join(sorted({c["title"] or c["doc_id"] for c in out["citations"]}))})
    if out["sql"]:
        body.append({"type": "ActionSet", "actions": [{"type": "Action.ShowCard", "title": "Ver SQL",
                                                       "card": _card([{"type": "TextBlock", "text": s, "fontType": "Monospace", "wrap": True} for s in out["sql"]])}]})
    rid = out["request_id"]
    actions = [{"type": "Action.Execute", "title": "Correcta", "verb": "feedback", "data": {"request_id": rid, "correct": True}},
               {"type": "Action.ShowCard", "title": "Incorrecta", "card": _card(
                   [{"type": "Input.Text", "id": "comment", "isMultiline": True, "label": "Qué está mal"},
                    {"type": "Input.Text", "id": "expected", "label": "Respuesta esperada (si la conoce)"}],
                   [{"type": "Action.Execute", "title": "Enviar a BI", "verb": "feedback", "data": {"request_id": rid, "correct": False}}])}]
    if out["verified"] and channels:
        actions.append({"type": "Action.ShowCard", "title": "Compartir", "card": _card(
            [{"type": "Input.ChoiceSet", "id": "channel", "label": "Canal de Teams", "choices": [{"title": c, "value": c} for c in channels]}],
            [{"type": "Action.Execute", "title": "Preparar", "verb": "share", "data": {"request_id": rid}}])})
    return _card(body, actions)


def share_card(p: dict) -> dict:
    m = p["message"]
    return _card([{"type": "TextBlock", "text": f"Compartir en {p['channel']}", "weight": "Bolder"},
                  {"type": "TextBlock", "text": m["question"], "wrap": True, "isSubtle": True},
                  {"type": "TextBlock", "text": m["answer"], "wrap": True},
                  {"type": "TextBlock", "text": f"Vence: {p['expires_at'][:16]} UTC", "isSubtle": True}],
                 [{"type": "Action.Execute", "title": "Publicar", "verb": "share_confirm", "data": {"proposal_id": p["id"]}},
                  {"type": "Action.Execute", "title": "Descartar", "verb": "share_cancel", "data": {"proposal_id": p["id"]}}])


def teams_message(p: dict) -> dict:
    """Formato que acepta el desencadenador "Cuando se recibe una solicitud de webhook de Teams" de Workflows."""
    m = p["message"]
    card = _card([{"type": "TextBlock", "text": m["question"], "weight": "Bolder", "wrap": True},
                  {"type": "TextBlock", "text": m["answer"], "wrap": True},
                  {"type": "TextBlock", "text": f"Compartido por {m['shared_by']} desde el asistente de ventas (cifras verificadas contra Snowflake)",
                   "isSubtle": True, "wrap": True}])
    return {"type": "message", "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive", "content": card}]}


def weekly_card(rep: dict) -> dict:
    body = [{"type": "TextBlock", "text": f"Clientes con caída de volumen, semana del {rep['periodo']['actual'][1]}", "weight": "Bolder", "wrap": True},
            {"type": "TextBlock", "text": rep["nota"]["resumen"], "wrap": True}]
    if rep["clientes"]:
        body += _table({"columns": ["cliente", "territorio", "anterior", "actual", "variacion_pct"],
                        "rows": [[c["cliente"], c["territorio"], c["anterior"], c["actual"], c["variacion_pct"]] for c in rep["clientes"]]})
    for p in rep["nota"]["prioridades"]:
        body.append({"type": "TextBlock", "text": f"{p['cliente']}: {p['accion']}", "wrap": True})
    body.append({"type": "TextBlock", "isSubtle": True, "wrap": True,
                 "text": f"Cajas de las últimas {rep['reglas'].get('semanas', 4)} semanas contra las {rep['reglas'].get('semanas', 4)} anteriores; umbral {rep['reglas'].get('caida_pct', 20)} %."})
    return _card(body)
