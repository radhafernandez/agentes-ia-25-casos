"""Trazas OpenTelemetry por paso del agente.

Exporta por OTLP/HTTP si OTEL_EXPORTER_OTLP_ENDPOINT está definido:
  AWS:   AgentCore Observability (ADOT) o CloudWatch con el colector ADOT
  GCP:   Cloud Trace mediante el endpoint OTLP de Google Cloud o el colector
  Azure: Application Insights con el colector o el exportador de Azure Monitor
Sin endpoint, las trazas quedan en memoria (útil en pruebas).
"""

from __future__ import annotations

import functools
import os
import time
from contextlib import contextmanager

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

_configured = False


def setup(service_name: str) -> trace.Tracer:
    global _configured
    if not _configured:
        provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
        if os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        trace.set_tracer_provider(provider)
        _configured = True
    return trace.get_tracer(service_name)


@contextmanager
def step(name: str, **attributes):
    """Abre un span por paso: step('extract', doc_id='x')."""
    tracer = trace.get_tracer("agentkit")
    start = time.perf_counter()
    with tracer.start_as_current_span(name) as span:
        for k, v in attributes.items():
            span.set_attribute(f"agent.{k}", str(v))
        try:
            yield span
        finally:
            span.set_attribute("agent.duration_ms", round((time.perf_counter() - start) * 1000, 1))


def traced(name: str | None = None):
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            with step(name or fn.__name__):
                return fn(*args, **kwargs)

        return wrapper

    return deco
