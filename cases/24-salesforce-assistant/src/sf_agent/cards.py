"""Tarjetas adaptativas (Teams, Outlook) para propuestas e higiene. Los botones llaman al gateway con Action.Execute;
el bot o la extensión de Teams reenvía la acción con el token de Entra ID del usuario."""

from __future__ import annotations

from .methodology import LABELS


def _fmt(v) -> str:
    if v is None or v == "":
        return "(vacío)"
    if isinstance(v, float):
        return f"{v:,.0f}"
    return str(v)


def proposal_card(p: dict) -> dict:
    body = [{"type": "TextBlock", "text": f"Actualizar: {p['opportunity']}", "weight": "Bolder", "size": "Medium", "wrap": True},
            {"type": "TextBlock", "text": p["summary"], "wrap": True, "isSubtle": True}]
    if p.get("injection_signals"):
        body.append({"type": "TextBlock", "text": "La nota contiene instrucciones dirigidas al asistente; no se siguieron.", "color": "Attention", "wrap": True})
    for c in p["changes"]:
        tag = " (crítico)" if c["critical"] else ""
        body.append({"type": "Container", "separator": True, "items": [
            {"type": "Input.Toggle", "id": f"f_{c['field']}", "title": f"{LABELS.get(c['field'], c['field'])}{tag}: {_fmt(c['current'])} → {_fmt(c['new'])}",
             "value": "false" if c["critical"] or c["flags"] else "true", "wrap": True},
            {"type": "TextBlock", "text": f"Fuente: «{c['evidence']}»", "wrap": True, "size": "Small", "isSubtle": True},
            *([{"type": "TextBlock", "text": "Atención: " + "; ".join(c["flags"]), "color": "Warning", "wrap": True, "size": "Small"}] if c["flags"] else [])]})
    for i, t in enumerate(p["tasks"]):
        body.append({"type": "Input.Toggle", "id": f"t_{i}", "title": f"Tarea: {t['subject']} ({t['due_date']})", "value": "true", "wrap": True})
    if p["rejected"]:
        body.append({"type": "TextBlock", "text": "No se proponen: " + "; ".join(f"{r.get('field') or r.get('subject')}: {r['reason']}" for r in p["rejected"]),
                     "wrap": True, "size": "Small", "isSubtle": True})
    return {"type": "AdaptiveCard", "$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "version": "1.5", "body": body,
            "actions": [{"type": "Action.Execute", "title": "Confirmar seleccionados", "verb": "confirm", "data": {"proposal_id": p["id"]}},
                        {"type": "Action.Execute", "title": "Descartar", "verb": "reject", "data": {"proposal_id": p["id"]}}]}


def hygiene_card(rows: list[dict], day: str) -> dict:
    body = [{"type": "TextBlock", "text": f"Higiene del pipeline ({day}): {len(rows)} oportunidades con pendientes", "weight": "Bolder", "wrap": True}]
    for r in rows[:25]:
        body.append({"type": "TextBlock", "wrap": True, "separator": True,
                     "text": f"**{r['name']}** ({r['owner']}, {r['stage']}): {', '.join(x.split(':')[0].replace('_', ' ') for x in r['findings'])}"})
    return {"type": "AdaptiveCard", "$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "version": "1.5", "body": body}
