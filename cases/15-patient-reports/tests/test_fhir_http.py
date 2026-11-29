import json

import httpx
import pytest

from report_agent.fhir import HttpFhirClient, _SigV4


def test_pagination_and_patient_param():
    seen = []

    def handler(req: httpx.Request):
        seen.append(str(req.url))
        if "page=2" in str(req.url):
            return httpx.Response(200, json={"resourceType": "Bundle", "entry": [{"resource": {"resourceType": "Observation", "id": "o2"}}]})
        return httpx.Response(200, json={"resourceType": "Bundle", "entry": [{"resource": {"resourceType": "Observation", "id": "o1"}},
                                                                             {"resource": {"resourceType": "OperationOutcome"}}],
                                         "link": [{"relation": "next", "url": "https://fhir.example/Observation?patient=p-1&page=2"}]})

    c = HttpFhirClient("https://fhir.example/", None)
    c.http = httpx.Client(transport=httpx.MockTransport(handler))
    assert [r["id"] for r in c.search("Observation", {"patient": "p-1"})] == ["o1", "o2"]
    assert "patient=p-1" in seen[0] and "_count=100" in seen[0]


def test_sigv4_adds_aws_headers(monkeypatch):
    pytest.importorskip("boto3")  # extra [aws]; en CI base se omite
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIDEXAMPLE")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secreto-de-prueba")
    captured = {}

    def handler(req):
        captured.update(req.headers)
        return httpx.Response(201, json={"resourceType": "DocumentReference", "id": "d1"})

    c = HttpFhirClient("https://healthlake.us-east-1.amazonaws.com/datastore/abc/r4", _SigV4("us-east-1"))
    c.http = httpx.Client(auth=_SigV4("us-east-1"), transport=httpx.MockTransport(handler))
    out = c.create({"resourceType": "DocumentReference", "status": "current"})
    assert out["id"] == "d1"
    assert captured["authorization"].startswith("AWS4-HMAC-SHA256") and "healthlake" in captured["authorization"]
    assert "x-amz-date" in captured and json.loads(json.dumps(out))
