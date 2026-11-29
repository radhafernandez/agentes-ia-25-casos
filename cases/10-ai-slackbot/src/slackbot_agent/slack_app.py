"""Aplicación de Slack (Bolt para Python) en modo HTTP.

- Se responde a Slack en menos de 3 segundos (ack) y el trabajo pesado corre en un listener diferido (lazy):
  en AWS Lambda, Bolt reinvoca la misma función de forma asíncrona; en Cloud Run y Container Apps, en un hilo.
- La firma de cada solicitud (X-Slack-Signature) la verifica Bolt con el signing secret.
- El token del bot solo vive aquí: el hilo se descarga en este servicio y se entrega al núcleo como datos.
"""

from __future__ import annotations

import json
import os
import re

from slack_bolt import App

from . import app as assistant
from .core import to_blocks

SUMMARY_WORDS = re.compile(r"\b(resum|resumen|resume|tl;?dr)\w*", re.I)


def _secrets() -> tuple[str, str]:
    """SLACK_BOT_TOKEN y SLACK_SIGNING_SECRET por variable de entorno, o desde AWS Secrets Manager (SLACK_SECRET_ARN)."""
    token, secret = os.getenv("SLACK_BOT_TOKEN"), os.getenv("SLACK_SIGNING_SECRET")
    if (not token or not secret) and os.getenv("SLACK_SECRET_ARN"):
        import boto3

        val = json.loads(boto3.client("secretsmanager").get_secret_value(SecretId=os.environ["SLACK_SECRET_ARN"])["SecretString"])
        token, secret = val["bot_token"], val["signing_secret"]
    if not token or not secret:
        raise RuntimeError("Faltan SLACK_BOT_TOKEN y SLACK_SIGNING_SECRET")
    return token, secret


def _thread(client, channel: str, ts: str) -> list[dict]:
    out, cursor = [], None
    while True:
        r = client.conversations_replies(channel=channel, ts=ts, limit=200, cursor=cursor)
        out += [{"ts": m["ts"], "user": m.get("user") or m.get("bot_id", "?"), "text": m.get("text", "")} for m in r["messages"] if not m.get("bot_id")]
        cursor = (r.get("response_metadata") or {}).get("next_cursor")
        if not cursor or len(out) >= 200:
            return out


def _clean(text: str) -> str:
    return re.sub(r"<@[A-Z0-9]+>", "", text or "").strip()


def build_app(process_before_response: bool = False, token: str | None = None, signing_secret: str | None = None, **kwargs) -> App:
    if "authorize" in kwargs:  # pruebas o instalación multi-espacio con su propio almacén de tokens
        app = App(signing_secret=signing_secret, process_before_response=process_before_response, **kwargs)
    else:
        if token is None or signing_secret is None:
            token, signing_secret = _secrets()
        app = App(token=token, signing_secret=signing_secret, process_before_response=process_before_response, **kwargs)

    def _reply(client, channel, thread_ts, event, text, force=None):
        thread_messages = _thread(client, channel, thread_ts) if (force or SUMMARY_WORDS.search(text)) and thread_ts else None
        reply = assistant.handle({"text": text, "user": event.get("user"), "channel": channel, "thread_messages": thread_messages, "force": force})
        client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=reply.text[:3000], blocks=to_blocks(reply))

    def ack_only(ack):
        ack()

    def on_mention(event, client):
        thread_ts = event.get("thread_ts") or event["ts"]
        _reply(client, event["channel"], thread_ts, event, _clean(event.get("text", "")))

    def on_dm(event, client):
        if event.get("channel_type") != "im" or event.get("bot_id") or event.get("subtype"):
            return
        _reply(client, event["channel"], event.get("thread_ts"), event, event.get("text", ""))

    def on_command(body, respond):
        reply = assistant.handle({"text": body.get("text", ""), "user": body.get("user_id"), "channel": body.get("channel_id")})
        respond(response_type="ephemeral", text=reply.text[:3000], blocks=to_blocks(reply))

    def on_summary_shortcut(body, client):
        msg = body["message"]
        channel = body["channel"]["id"]
        thread_ts = msg.get("thread_ts") or msg["ts"]
        _reply(client, channel, thread_ts, {"user": body["user"]["id"]}, "resumir hilo", force="resumir_hilo")

    app.event("app_mention")(ack=ack_only, lazy=[on_mention])
    app.event("message")(ack=ack_only, lazy=[on_dm])
    app.command("/asistente")(ack=lambda ack: ack("Procesando..."), lazy=[on_command])
    app.shortcut("resumir_hilo")(ack=ack_only, lazy=[on_summary_shortcut])
    return app
