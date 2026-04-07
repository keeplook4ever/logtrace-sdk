"""
OpenTelemetry configuration module for FastAPI applications.
"""

from __future__ import annotations

import logging
import os
import socket

from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import SERVICE_NAME, SERVICE_VERSION, Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased

logger = logging.getLogger(__name__)


def _normalize_otlp_endpoint(endpoint: str) -> str:
    # Support "otel-collector:4317" (no scheme)
    if "://" not in endpoint:
        return f"http://{endpoint}"
    return endpoint


def setup_telemetry(
    service_name: str,
    service_version: str = "1.0.0",
    otlp_endpoint: str | None = None,
    environment: str = "development",
) -> tuple[TracerProvider, MeterProvider]:
    otlp_endpoint = _normalize_otlp_endpoint(
        otlp_endpoint or os.getenv("OTLP_ENDPOINT", "http://localhost:4317")
    )
    sampling_ratio = float(os.getenv("OTEL_TRACES_SAMPLER_RATIO", "1.0"))
    metric_interval = int(os.getenv("OTEL_METRIC_EXPORT_INTERVAL", "60000"))

    resource_attrs = {
        SERVICE_NAME: service_name,
        SERVICE_VERSION: service_version,
        "deployment.environment": environment,
    }

    if instance_id := os.getenv("OTEL_SERVICE_INSTANCE_ID"):
        resource_attrs["service.instance.id"] = instance_id
    else:
        try:
            resource_attrs["service.instance.id"] = socket.gethostname()
        except Exception:
            pass

    if namespace := os.getenv("OTEL_SERVICE_NAMESPACE"):
        resource_attrs["service.namespace"] = namespace

    resource = Resource.create(attributes=resource_attrs)

    tracer_provider = _setup_traces(resource, otlp_endpoint, sampling_ratio)
    meter_provider = _setup_metrics(resource, otlp_endpoint, metric_interval)

    logger.info(
        "OpenTelemetry initialized",
        extra={
            "otlp_endpoint": otlp_endpoint,
            "sampling_ratio": sampling_ratio,
            "metric_interval_ms": metric_interval,
            "service_name": service_name,
            "environment": environment,
        },
    )

    return tracer_provider, meter_provider


def _setup_traces(resource: Resource, endpoint: str, sampling_ratio: float) -> TracerProvider:
    existing = trace.get_tracer_provider()
    if isinstance(existing, TracerProvider):
        # Important: avoid silent "no-op confusion"
        logger.info("TracerProvider already configured; skipping setup")
        return existing

    sampler = ParentBased(root=TraceIdRatioBased(sampling_ratio))
    tracer_provider = TracerProvider(resource=resource, sampler=sampler)

    span_exporter = OTLPSpanExporter(endpoint=endpoint, insecure=True)
    span_processor = BatchSpanProcessor(span_exporter)
    tracer_provider.add_span_processor(span_processor)

    trace.set_tracer_provider(tracer_provider)
    return tracer_provider


def _setup_metrics(resource: Resource, endpoint: str, export_interval_ms: int) -> MeterProvider:
    existing = metrics.get_meter_provider()
    if isinstance(existing, MeterProvider):
        logger.info("MeterProvider already configured; skipping setup")
        return existing

    # 检查是否禁用 metrics（通过环境变量）
    if os.getenv("OTEL_METRICS_ENABLED", "true").lower() in ("false", "0", "no"):
        logger.info("Metrics export disabled via OTEL_METRICS_ENABLED")
        # 返回一个 no-op MeterProvider
        meter_provider = MeterProvider(resource=resource, metric_readers=[])
        metrics.set_meter_provider(meter_provider)
        return meter_provider

    try:
        metric_exporter = OTLPMetricExporter(endpoint=endpoint, insecure=True)
        metric_reader = PeriodicExportingMetricReader(
            exporter=metric_exporter,
            export_interval_millis=export_interval_ms,
        )

        meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])
        metrics.set_meter_provider(meter_provider)
        return meter_provider
    except Exception as e:
        # 如果 metrics 导出配置失败，记录警告但不中断程序
        logger.warning(
            f"Failed to setup metrics export: {e}. Metrics will be disabled.",
            exc_info=True,
        )
        # 返回一个 no-op MeterProvider
        meter_provider = MeterProvider(resource=resource, metric_readers=[])
        metrics.set_meter_provider(meter_provider)
        return meter_provider


def shutdown_telemetry():
    try:
        tracer_provider = trace.get_tracer_provider()
        if isinstance(tracer_provider, TracerProvider):
            tracer_provider.shutdown()
            logger.info("TracerProvider shutdown complete")

        meter_provider = metrics.get_meter_provider()
        if isinstance(meter_provider, MeterProvider):
            meter_provider.shutdown()
            logger.info("MeterProvider shutdown complete")
    except Exception as e:
        logger.error(f"Error shutting down OpenTelemetry: {e}")
