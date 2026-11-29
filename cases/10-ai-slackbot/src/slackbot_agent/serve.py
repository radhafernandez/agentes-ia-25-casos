"""Puntos de entrada HTTP del gateway de Slack.

- AWS Lambda (imagen de contenedor): slackbot_agent.serve.lambda_handler
- Cloud Run y Azure Container Apps: gunicorn "slackbot_agent.serve:create_flask_app()" -b 0.0.0.0:8080
"""

from __future__ import annotations

_lambda = None


def lambda_handler(event, context):
    global _lambda
    if _lambda is None:
        from slack_bolt.adapter.aws_lambda import SlackRequestHandler

        from .slack_app import build_app

        _lambda = SlackRequestHandler(build_app(process_before_response=True))
    return _lambda.handle(event, context)


def create_flask_app():
    from flask import Flask, request
    from slack_bolt.adapter.flask import SlackRequestHandler

    from .slack_app import build_app

    handler = SlackRequestHandler(build_app())
    flask_app = Flask(__name__)

    @flask_app.post("/slack/events")
    def slack_events():
        return handler.handle(request)

    @flask_app.get("/healthz")
    def health():
        return {"status": "ok"}

    return flask_app
