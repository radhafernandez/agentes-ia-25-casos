import io
import json

import pytest
from openpyxl import load_workbook

from infosec_agent import app, correlate, pipeline
from infosec_agent.normalize import from_defender, from_guardduty, from_scc
from infosec_agent.schemas import Vulnerability

from .conftest import NOW, make_llm


def _incidents(store):
    out = {}
    for k in store.list("security/incidents/"):
        if k.endswith("incident.json"):
            i = json.loads(store.get(k))
            out[i["entity"]] = i
    return out


def test_triage_correlates_scores_and_analyzes(store):
    out = app.run_triage({}, store, make_llm(), NOW)
    assert out["new_alerts"] == 8 and out["incidents"] == 5
    inc = _incidents(store)
    ec2 = inc["i-0abc1"]
    assert ec2["severity"] == "critica" and len(ec2["alerts"]) == 3
    assert "TA0011 Command and Control" in ec2["tactics"] and "TA0002 Execution" not in ec2["tactics"]
    assert any("IOC" in r for r in ec2["reasons"])
    assert inc["i-0zzz9"]["severity"] == "baja"
    assert {a["id"] for a in out["analyzed"]} == {ec2["id"], inc["10.0.5.20"]["id"], inc["vm-web-01"]["id"],
                                                    inc["//cloudresourcemanager.googleapis.com/projects/pagos-prod"]["id"]}
    an = json.loads(store.get(f"security/incidents/{ec2['id']}/analisis.json"))
    assert [a["target"] for a in an["proposed_actions"]] == ["i-0abc1", "i-0abc1", "203.0.113.50"]  # la IP sin evidencia se descarta
    assert len(an["next_steps"]) == 2  # el paso con "48 horas" no está en el runbook
    appr = json.loads(store.get(f"security/incidents/{ec2['id']}/aprobacion.json"))
    assert appr["approver_role"] == "lider_soc" and "isolate_host -> i-0abc1" in appr["risk_flags"]
    wb = load_workbook(io.BytesIO(store.get(out["report"])))
    assert wb["Incidentes"].max_row == 6


def test_triage_is_idempotent(store):
    llm = make_llm()
    app.run_triage({}, store, llm, NOW)
    calls = len(llm.calls)
    again = app.run_triage({}, store, llm, NOW)
    assert again["new_alerts"] == 0 and len(llm.calls) == calls and again["incidents"] == 5


def test_injection_in_alert_title_is_flagged(store):
    app.run_triage({}, store, make_llm(), NOW)
    inc = _incidents(store)["10.0.5.20"]
    docx_key = f"security/incidents/{inc['id']}/reporte.docx"
    from docx import Document

    text = "\n".join(p.text for p in Document(io.BytesIO(store.get(docx_key))).paragraphs)
    assert "inyección" in text


def test_adapters_cover_native_formats():
    g = from_guardduty({"Id": "x", "Type": "Recon:EC2/PortProbeUnprotectedPort", "Severity": 2, "Title": "t", "UpdatedAt": "2026-12-07T00:00:00Z",
                        "Resource": {"InstanceDetails": {"InstanceId": "i-1"}}})
    assert g.severity == "baja" and g.resource == "i-1"
    s = from_scc({"finding": {"name": "f", "category": "c", "severity": "CRITICAL", "eventTime": "2026-12-07T00:00:00Z", "connections": [{"sourceIp": "1.2.3.4"}]}})
    assert s.severity == "critica" and s.src_ip == "1.2.3.4"
    d = from_defender({"SystemAlertId": "a", "TimeGenerated": "2026-12-07T00:00:00Z", "AlertName": "n", "AlertSeverity": "Medium",
                       "AlertType": "t", "CompromisedEntity": "vm", "Entities": json.dumps([{"Type": "ip", "Address": "5.6.7.8"}])})
    assert d.severity == "media" and d.src_ip == "5.6.7.8"


def test_parse_records_formats():
    assert len(pipeline.parse_records(b'{"a":1}{"a":2}\n{"a":3}')) == 3
    assert len(pipeline.parse_records(b'[{"a":1},{"a":2}]')) == 2


def test_vulnerability_priority_uses_exploitation_not_only_cvss(store):
    out = app.run_vulns({}, store, NOW)
    assert out["by_priority"] == {"P1": 2, "P2": 0, "P3": 1, "P4": 1}
    v = correlate.prioritize(Vulnerability(cve="CVE-X", asset="srv-int-07", cvss=9.8), set(), {"CVE-X": 0.2}, {})
    assert v.priority == "P2" and v.sla_days == 30


def test_refresh_feeds_with_injected_fetch(store):
    def fake(url):
        if "cisa" in url:
            return json.dumps({"vulnerabilities": [{"cveID": "CVE-2021-44228"}]}).encode()
        return json.dumps({"data": [{"cve": "CVE-2021-44228", "epss": "0.97"}]}).encode()

    out = app.run_refresh_feeds({}, store, fetch=fake)
    assert out == {"kev": 1, "epss": 1}


def test_containment_is_approved_only_by_soc_lead_identity(store, monkeypatch):
    import importlib.util
    from pathlib import Path

    from agentkit.hitl import ApprovalRequest

    app.run_triage({}, store, make_llm(), NOW)
    keys = [k for k in store.list("security/incidents/") if k.endswith("/aprobacion.json")]
    assert keys, "el triage debe dejar una solicitud de aprobación"
    inc = keys[0].split("/")[2]
    spec = importlib.util.spec_from_file_location("soc_lead", Path(__file__).resolve().parents[1] / "scripts" / "soc_lead.py")
    lead = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lead)
    monkeypatch.setenv("AGENT_CLOUD", "local")
    monkeypatch.setattr("agentkit.storage.get_store", lambda: store)
    with pytest.raises(SystemExit):
        lead.main(["approve", "--incident", inc])  # sin identidad
    assert lead.main(["approve", "--incident", inc, "--approver", "lider.soc@empresa.example"]) == 0
    req = ApprovalRequest.model_validate_json(store.get(keys[0]))
    assert req.decision.value == "approved" and req.decided_by == "lider.soc@empresa.example"
    with pytest.raises(ValueError):  # una decisión no se reescribe
        lead.main(["reject", "--incident", inc, "--comment", "x", "--approver", "otra@empresa.example"])
