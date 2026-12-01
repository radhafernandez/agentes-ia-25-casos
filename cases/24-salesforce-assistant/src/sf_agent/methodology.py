"""Metodología comercial como código: validación de cambios propuestos y reglas de higiene del pipeline.

Cambio propuesto válido:
  - el campo está en la lista editable y el valor respeta su tipo (lista de selección, moneda, fecha, texto);
  - trae evidencia literal de la nota o transcripción; en moneda, la cifra está en la evidencia;
  - si cambia la etapa, se cumplen los criterios de salida de la etapa destino con los valores actuales más los propuestos
    (campos MEDDICC, monto, roles de contacto); saltar etapas o retroceder se marca para el vendedor;
  - la fecha de cierre de una oportunidad abierta no queda en el pasado.
Los campos críticos (etapa, monto, fecha de cierre, categoría de pronóstico) siempre requieren confirmación.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

from agentkit.citations import numbers_in, parse_number


def _fold(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFD", (s or "").lower()) if unicodedata.category(c) != "Mn")
    return " ".join(re.findall(r"[\w%.,$]+", s))


def literal(evidence: str, source: str) -> bool:
    e = _fold(evidence).strip(" .,")
    return len(e) >= 12 and e in _fold(source)


def stage_index(cfg: dict, name: str) -> int:
    return next((i for i, s in enumerate(cfg["stages"]) if s["name"] == name), -1)


def missing_for_stage(cfg: dict, stage: str, state: dict, roles: list[str]) -> list[str]:
    s = cfg["stages"][stage_index(cfg, stage)]
    miss = [f for f in s.get("requires", []) if not str(state.get(f) or "").strip()]
    if s.get("requires_amount") and not state.get("Amount"):
        miss.append("Amount")
    need = s.get("requires_contact_role") or []
    if need and not any(r in roles for r in need):
        miss.append(f"rol de contacto ({' o '.join(need)})")
    return miss


def validate(changes: list[dict], current: dict, roles: list[str], cfg: dict, source: str, today: date) -> tuple[list[dict], list[dict]]:
    ok: list[dict] = []
    rejected: list[dict] = []
    editable, critical = cfg["editable"], set(cfg["critical"])
    state = dict(current)
    for c in changes:
        f, v, ev = c.get("field"), c.get("value"), c.get("evidence", "")
        spec = editable.get(f)
        if not spec:
            rejected.append({**c, "reason": "campo no editable por el asistente"})
            continue
        if not literal(ev, source):
            rejected.append({**c, "reason": "la evidencia no está literal en la nota"})
            continue
        flags = []
        t = spec["type"]
        if t == "picklist":
            allowed = [s["name"] for s in cfg["stages"]] if f == "StageName" else cfg.get("forecast_categories", [])
            if v not in allowed:
                rejected.append({**c, "reason": f"valor fuera de la lista: {v}"})
                continue
        elif t == "currency":
            num = v if isinstance(v, (int, float)) else parse_number(str(v))
            if num is None or num < 0:
                rejected.append({**c, "reason": "monto inválido"})
                continue
            if f"{float(num):.4f}".rstrip("0").rstrip(".") not in numbers_in(ev):
                rejected.append({**c, "reason": "la cifra no está en la evidencia"})
                continue
            v = float(num)
            if current.get(f) and abs(v - current[f]) / current[f] * 100 > spec.get("max_change_pct", 100):
                flags.append(f"cambio de {abs(v - current[f]) / current[f] * 100:.0f} % en el monto")
        elif t == "date":
            try:
                d = date.fromisoformat(str(v))
            except ValueError:
                rejected.append({**c, "reason": "fecha inválida (AAAA-MM-DD)"})
                continue
            if d < today and not cfg["stages"][stage_index(cfg, state.get("StageName", ""))].get("closed"):
                rejected.append({**c, "reason": "fecha de cierre en el pasado para una oportunidad abierta"})
                continue
            v = d.isoformat()
        elif t == "text":
            v = str(v).strip()
            if len(v) > spec.get("max_length", 255):
                rejected.append({**c, "reason": f"más de {spec.get('max_length', 255)} caracteres"})
                continue
        if v == current.get(f) or (v in ("", None) and not current.get(f)):
            continue
        state[f] = v
        ok.append({"field": f, "current": current.get(f), "new": v, "evidence": ev, "critical": f in critical, "flags": flags})
    for ch in [c for c in ok if c["field"] == "StageName"]:
        to, frm = stage_index(cfg, ch["new"]), stage_index(cfg, current.get("StageName", ""))
        target = cfg["stages"][to]
        if not target.get("closed") and (miss := missing_for_stage(cfg, ch["new"], state, roles)):
            ok.remove(ch)
            rejected.append({"field": "StageName", "value": ch["new"], "evidence": ch["evidence"],
                             "reason": f"criterios de salida pendientes para {ch['new']}: {', '.join(miss)}"})
            continue
        if to < frm and not target.get("closed"):
            ch["flags"].append("retrocede de etapa")
        elif to - frm > 1 and not target.get("closed"):
            ch["flags"].append("salta etapas")
    return ok, rejected


def hygiene(opps: list[dict], roles_by_opp: dict[str, list[str]], cfg: dict, today: date) -> dict[str, list[str]]:
    """Hallazgos por oportunidad abierta: sin próximo paso, cierre vencido, sin actividad, etapa incoherente."""
    h = cfg["hygiene"]
    amount_from = stage_index(cfg, h["amount_required_from"])
    commit_from = stage_index(cfg, h["commit_requires_stage"])
    out: dict[str, list[str]] = {}
    for o in opps:
        f = []
        idx = stage_index(cfg, o.get("StageName", ""))
        if not str(o.get("NextStep") or "").strip():
            f.append("sin_proximo_paso")
        if o.get("CloseDate") and date.fromisoformat(o["CloseDate"]) < today:
            f.append("cierre_vencido")
        last = o.get("LastActivityDate")
        if not last or (today - date.fromisoformat(last)).days > h["inactivity_days"]:
            f.append("sin_actividad")
        if idx >= amount_from and not o.get("Amount"):
            f.append("sin_monto")
        if o.get("ForecastCategoryName") == "Commit" and idx < commit_from:
            f.append("commit_en_etapa_temprana")
        if idx >= 0 and not cfg["stages"][idx].get("closed"):
            miss = missing_for_stage(cfg, o["StageName"], o, roles_by_opp.get(o["Id"], []))
            if miss:
                f.append("criterios_incompletos: " + ", ".join(miss))
        if f:
            out[o["Id"]] = f
    return out


LABELS = {"StageName": "Etapa", "Amount": "Monto", "CloseDate": "Fecha de cierre", "NextStep": "Próximo paso", "ForecastCategoryName": "Categoría de pronóstico",
          "Metrics__c": "Métricas (MEDDICC)", "Economic_Buyer__c": "Comprador económico (MEDDICC)", "Decision_Criteria__c": "Criterios de decisión (MEDDICC)",
          "Decision_Process__c": "Proceso de decisión (MEDDICC)", "Identified_Pain__c": "Dolor identificado (MEDDICC)", "Champion__c": "Campeón (MEDDICC)"}
