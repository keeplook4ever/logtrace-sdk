from __future__ import annotations

from .logger import configure_logging, get_logger
from .telemetry import setup_telemetry, shutdown_telemetry
from .tracing import trace_method, trace_block, trace_step, add_span_attributes, get_tracer

# FastAPI middleware is optional; don't fail importing the package if fastapi isn't installed.
try:
    from .middleware import RequestContextMiddleware, setup_request_context_middleware
except ModuleNotFoundError:
    RequestContextMiddleware = None  # type: ignore[assignment, misc]
    setup_request_context_middleware = None  # type: ignore[assignment]


__all__ = [
    "configure_logging",
    "get_logger",
    "setup_telemetry",
    "shutdown_telemetry",
    "trace_method",
    "trace_block",
    "trace_step",
    "add_span_attributes",
    "get_tracer",
    "RequestContextMiddleware",
    "setup_request_context_middleware",
]
