from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timezone
from fastapi import FastAPI, Request
from prometheus_client import Counter, Histogram, make_asgi_app, start_http_server

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

logger = logging.getLogger(__name__)

HTTP_REQUESTS = Counter(
    "http_requests_total",
    "Jumlah request HTTP",
    ["service", "method", "route", "status"],
)
HTTP_DURATION = Histogram(
    "http_request_duration_seconds",
    "Durasi request HTTP",
    ["service", "method", "route"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
EVENT_PROCESSED = Counter("events_processed_total", "Jumlah event berhasil diproses", ["service"])
EVENT_ERRORS = Counter("event_processing_errors_total", "Jumlah event gagal diproses", ["service"])
EVENT_DURATION = Histogram(
    "event_processing_duration_seconds",
    "Durasi pemrosesan event",
    ["service"],
    buckets=(0.01, 0.05, 0.1, 0.5, 1, 2.5, 5, 10, 30),
)
CACHE_OPERATIONS = Counter(
    "cache_operations_total",
    "Jumlah operasi cache Redis",
    ["namespace", "result"],
)


class JsonLogFormatter(logging.Formatter):
    def __init__(self, service_name: str):
        super().__init__()
        self.service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        from opentelemetry import trace

        span_context = trace.get_current_span().get_span_context()
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "service": self.service_name,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if span_context.is_valid:
            payload["trace_id"] = format(span_context.trace_id, "032x")
            payload["span_id"] = format(span_context.span_id, "016x")
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(service_name: str) -> None:
    service_name = os.getenv("OTEL_SERVICE_NAME", service_name)
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter(service_name))
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        handlers=[handler],
        force=True,
    )


_TRACING_CONFIGURED = False

def configure_tracing(service_name: str) -> trace.Tracer:
    global _TRACING_CONFIGURED
    if os.getenv("OTEL_SDK_DISABLED", "false").strip().lower() in {"1", "true", "yes", "on"}:
        return trace.get_tracer(service_name)
    if not _TRACING_CONFIGURED:
        endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://jaeger:4318").rstrip("/")
        service_name = os.getenv("OTEL_SERVICE_NAME", service_name)
        provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
        exporter = OTLPSpanExporter(endpoint=f"{endpoint}/v1/traces", timeout=3)
        provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)
        _TRACING_CONFIGURED = True
    return trace.get_tracer(service_name)


def instrument_api(app: FastAPI, service_name: str) -> None:
    configure_logging(service_name)
    tracer = configure_tracing(service_name)

    @app.middleware("http")
    async def request_metrics(request: Request, call_next):
        started = time.perf_counter()
        status_code = "500"
        route = request.scope.get("route")
        route_name = getattr(route, "path", request.url.path)
        try:
            with tracer.start_as_current_span(f"{request.method} {route_name}") as span:
                span.set_attribute("http.request.method", request.method)
                span.set_attribute("url.path", request.url.path)
                response = await call_next(request)
                status_code = str(response.status_code)
                span.set_attribute("http.response.status_code", response.status_code)
                return response
        finally:
            HTTP_REQUESTS.labels(service_name, request.method, route_name, status_code).inc()
            HTTP_DURATION.labels(service_name, request.method, route_name).observe(time.perf_counter() - started)

    app.mount("/metrics", make_asgi_app())


def start_worker_metrics(port: int, service_name: str) -> None:
    configure_logging(service_name)
    configure_tracing(service_name)
    start_http_server(port)
