"""
FastAPI integration for logtrace-sdk.

This module intentionally contains ALL FastAPI-specific integrations:
- OpenTelemetry automatic instrumentation for FastAPI (FastAPIInstrumentor)
- Request context middleware wiring helper

Design:
- Importing logtrace core must NOT require fastapi.
- This module may require fastapi and opentelemetry-instrumentation-fastapi.
- All imports are lazy where possible, with clear error messages.

Recommended business usage:

    from fastapi import FastAPI
    from logtrace.logger import configure_logging
    from logtrace.telemetry import setup_telemetry
    from logtrace.integrations.fastapi import instrument_fastapi, setup_request_context_middleware

    configure_logging(service_name="my-svc", enable_opentelemetry=True)
    setup_telemetry(service_name="my-svc", otlp_endpoint="http://otel-collector:4317")

    app = FastAPI()
    setup_request_context_middleware(app)
    instrument_fastapi(app)
"""

from __future__ import annotations

from typing import Any, Callable, TYPE_CHECKING

# Optional typing only (no runtime dependency)
if TYPE_CHECKING:  # pragma: no cover
    from fastapi import FastAPI

# We reuse your SDK middleware implementation (already lazy-fastapi safe)
from ..middleware import (
    RequestContextMiddleware,
    setup_request_context_middleware as _setup_request_context_middleware,
)


def _require_fastapi() -> Any:
    """Import fastapi lazily with a clear error message."""
    try:
        import fastapi  # noqa: F401
        from fastapi import FastAPI as _FastAPI
        return _FastAPI
    except ModuleNotFoundError as e:
        raise ModuleNotFoundError(
            "FastAPI integration requires fastapi. "
            "Install via: pip install fastapi "
            "or (recommended) pip install 'logtrace-sdk[fastapi]'"
        ) from e


def _require_fastapi_instrumentor():
    """Import FastAPIInstrumentor lazily with a clear error message."""
    try:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        return FastAPIInstrumentor
    except ModuleNotFoundError as e:
        raise ModuleNotFoundError(
            "FastAPI OpenTelemetry instrumentation requires "
            "opentelemetry-instrumentation-fastapi. "
            "Install via: pip install opentelemetry-instrumentation-fastapi "
            "or (recommended) pip install 'logtrace-sdk[fastapi]'"
        ) from e


def instrument_fastapi(
    app: "FastAPI",
    *,
    excluded_urls: str = "/healthz,/livez,/readyz",
) -> None:
    """
    Enable OpenTelemetry auto instrumentation for FastAPI.

    Notes:
    - setup_telemetry() must be called BEFORE instrument_fastapi(app)
      so that spans use your configured TracerProvider/exporter.
    - This only instruments; it does not create providers/exporters.

    Args:
        app: FastAPI app instance
        excluded_urls: Comma-separated paths to exclude from tracing
    """
    FastAPICls = _require_fastapi()
    if not isinstance(app, FastAPICls):
        raise TypeError("app must be a fastapi.FastAPI instance")

    FastAPIInstrumentor = _require_fastapi_instrumentor()
    FastAPIInstrumentor.instrument_app(app, excluded_urls=excluded_urls)


def setup_request_context_middleware(
    app: "FastAPI",
    logger_factory: Callable[[], Any] | None = None,
    custom_context_extractor: Callable[[Any], dict] | None = None,
    *,
    enable_opentelemetry: bool | None = None,
    enable_sentry: bool | None = None,
    response_request_id_header: str = "X-Request-ID",
) -> None:
    """
    One-liner to attach logtrace request-context middleware to a FastAPI app.

    This is a thin wrapper over logtrace.middleware.setup_request_context_middleware
    and exists here for discoverability in FastAPI integration module.

    Args:
        app: FastAPI app instance
        logger_factory: Optional function returning a logger (structlog logger)
        custom_context_extractor: Optional function to extract extra context from request
        enable_opentelemetry: If None, read LOGTRACE_ENABLE_OTEL (default True)
        enable_sentry: If None, read LOGTRACE_ENABLE_SENTRY (default False)
        response_request_id_header: response header for request_id
    """
    FastAPICls = _require_fastapi()
    if not isinstance(app, FastAPICls):
        raise TypeError("app must be a fastapi.FastAPI instance")

    _setup_request_context_middleware(
        app,
        logger_factory=logger_factory,
        custom_context_extractor=custom_context_extractor,
        enable_opentelemetry=enable_opentelemetry,
        enable_sentry=enable_sentry,
        response_request_id_header=response_request_id_header,
    )


__all__ = [
    "instrument_fastapi",
    "setup_request_context_middleware",
    "RequestContextMiddleware",
]
