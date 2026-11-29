import hashlib
import hmac
import json
import threading
import time

from slackbot_agent import app

from .conftest import THREAD, make_llm


def test_question_answered_with_sources(store):
    r = app.handle({"text": "¿Cuántos días de vacaciones tengo?", "user": "U1", "channel": "C1"}, store, make_llm())
    assert r.kind == "pregunta" and "14" in r.text and r.sources == ["politica-vacaciones (p. 1)"]


def test_unsupported_answer_points_to_owner_channel(store):
    r = app.handle({"text": "¿La empresa cubre seguro para mi mascota?", "user": "U1", "channel": "C1"}, store, make_llm())
    assert "No encontré" in r.text and "#ayuda-general" in r.text and r.flags == ["sin_respuesta"]


def test_thread_summary_verified_and_injection_flagged(store):
    r = app.handle({"text": "resume este hilo, porfa", "user": "U1", "channel": "C1", "thread_messages": THREAD}, store, make_llm())
    assert "Migración aprobada" in r.text and "licencia" not in r.text
    assert "posible_inyeccion" in r.flags and any("descartados" in f for f in r.flags)


def test_request_creates_ticket_without_pii(store):
    r = app.handle({"text": "Necesito una laptop para una nueva analista", "user": "U7", "channel": "C1"}, store, make_llm())
    assert r.ticket_id and r.ticket_id.startswith("TI-")
    t = json.loads(store.get(f"slackbot/tickets/{r.ticket_id}.json"))
    assert t["requester"] == "U7" and "@empresa.com" not in t["description"]


def test_channel_allowlist_and_audit(store):
    store.put("slackbot/config.yaml", b"allowed_channels: [C_OK]\n", "text/yaml")
    r = app.handle({"text": "hola", "user": "U1", "channel": "C_OTRO"}, store, make_llm())
    assert r.kind == "bloqueado"
    dm = app.handle({"text": "hola", "user": "U1", "channel": "D123"}, store, make_llm())
    assert dm.kind == "saludo"
    audit = [k for k in store.list("slackbot/audit/")][0]
    lines = [json.loads(x) for x in store.get(audit).decode().splitlines()]
    assert all(len(x["user"]) == 12 for x in lines)  # usuario seudonimizado


def _signed(secret: str, body: str):
    ts = str(int(time.time()))
    sig = "v0=" + hmac.new(secret.encode(), f"v0:{ts}:{body}".encode(), hashlib.sha256).hexdigest()
    return {"X-Slack-Request-Timestamp": ts, "X-Slack-Signature": sig, "Content-Type": "application/json"}


def test_gateway_verifies_signature_and_acks(monkeypatch):
    from flask import Flask, request
    from slack_bolt.adapter.flask import SlackRequestHandler

    from slackbot_agent import slack_app

    called = threading.Event()
    monkeypatch.setattr(slack_app.assistant, "handle", lambda ev, *a, **k: (called.set(), app.Reply(text="ok", kind="saludo"))[1])
    from slack_bolt.authorization import AuthorizeResult

    def authorize(**kw):
        return AuthorizeResult(enterprise_id=None, team_id="T1", bot_token="xoxb-test", bot_user_id="UBOT", bot_id="B1")

    bolt = slack_app.build_app(signing_secret="secreto", authorize=authorize)
    handler = SlackRequestHandler(bolt)
    f = Flask(__name__)
    f.post("/slack/events")(lambda: handler.handle(request))
    client = f.test_client()
    body = json.dumps({"type": "event_callback", "team_id": "T1", "event": {"type": "app_mention", "user": "U1", "text": "<@UBOT> hola",
                                                                          "channel": "C1", "ts": "1.1"}})
    assert client.post("/slack/events", data=body, headers=_signed("otro", body)).status_code == 401
    assert client.post("/slack/events", data=body, headers=_signed("secreto", body)).status_code == 200
    assert called.wait(5)
