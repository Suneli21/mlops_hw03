import logging
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from nimbusdesk.core.config import settings

logger = logging.getLogger(__name__)


def init_tracing() -> None:
    if not settings.otel_enabled:
        return
    try:
        resource = Resource.create({"service.name": "nimbusdesk-agent"})
        provider = TracerProvider(resource=resource)
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otel_endpoint)))
        trace.set_tracer_provider(provider)
    except Exception:
        logger.exception("Tracing initialization failed")


def get_tracer():
    return trace.get_tracer("nimbusdesk")