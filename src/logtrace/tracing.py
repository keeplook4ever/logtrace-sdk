"""
OpenTelemetry tracing utilities.

Provides:
- @trace_method decorator for span creation
- safe span attribute injection (redaction)
- span_event helper (write key logs into Jaeger as span events)
"""

from __future__ import annotations

import inspect
import os
from collections.abc import Callable
from contextlib import contextmanager
from functools import wraps
from typing import Any

from opentelemetry import trace
from opentelemetry.trace import Span, Status, StatusCode

DEFAULT_TRACER_NAME = os.getenv("OTEL_TRACER_NAME", "logtrace")

SENSITIVE_KEYWORDS = {
    "token",
    "secret",
    "password",
    "code_verifier",
    "authorization_code",
    "authorization",
    "cookie",
    "set-cookie",
}

def get_tracer(name: str | None = None):
    """Get tracer. Name is instrumentation library name (NOT service.name)."""
    return trace.get_tracer(name or DEFAULT_TRACER_NAME)


def add_span_attributes(span: Span | None, **attributes: Any) -> None:
    if span is None or not span.is_recording():
        return

    for key, value in attributes.items():
        if value is None:
            continue

        key_lower = key.lower()
        if any(k in key_lower for k in SENSITIVE_KEYWORDS):
            span.set_attribute(key, "[REDACTED]")
            continue

        if isinstance(value, (str, int, float, bool)):
            span.set_attribute(key, value)
        elif isinstance(value, (list, tuple)):
            span.set_attribute(key, ",".join(str(v) for v in value))
        else:
            span.set_attribute(key, str(value))


def record_exception(span: Span | None, exc: Exception) -> None:
    if span is None or not span.is_recording():
        return

    span.record_exception(exc)
    span.set_status(Status(StatusCode.ERROR))
    span.set_attribute("error.type", exc.__class__.__name__)
    span.set_attribute("error.message", str(exc))


def current_trace_context() -> dict[str, str]:
    """Return trace_id/span_id for log correlation."""
    span = trace.get_current_span()
    if span and span.get_span_context().is_valid:
        ctx = span.get_span_context()
        return {
            "trace_id": format(ctx.trace_id, "032x"),
            "span_id": format(ctx.span_id, "016x"),
        }
    return {}


def span_event(name: str, **attrs: Any) -> None:
    """Write a lightweight event into current span (Jaeger shows it under span logs/events)."""
    span = trace.get_current_span()
    if span is None or not span.is_recording():
        return

    safe: dict[str, Any] = {}
    for k, v in attrs.items():
        if v is None:
            continue
        k_lower = k.lower()
        if any(s in k_lower for s in SENSITIVE_KEYWORDS):
            safe[k] = "[REDACTED]"
        else:
            safe[k] = v if isinstance(v, (str, int, float, bool)) else str(v)

    span.add_event(name, safe)


def trace_method(
    span_name: str | None = None,
    attributes: dict[str, Any] | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        is_async = inspect.iscoroutinefunction(func)
        qualname = func.__qualname__.replace(" ", "")
        default_span_name = qualname

        @wraps(func)
        async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
            with get_tracer().start_as_current_span(span_name or default_span_name) as current_span:
                if attributes:
                    add_span_attributes(current_span, **attributes)
                try:
                    return await func(*args, **kwargs)
                except Exception as e:
                    record_exception(current_span, e)
                    raise

        @wraps(func)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            with get_tracer().start_as_current_span(span_name or default_span_name) as current_span:
                if attributes:
                    add_span_attributes(current_span, **attributes)
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    record_exception(current_span, e)
                    raise

        return async_wrapper if is_async else sync_wrapper

    return decorator


@contextmanager
def trace_block(name: str, attributes: dict[str, Any] | None = None):
    tracer = get_tracer()
    with tracer.start_as_current_span(name) as span:
        if attributes:
            add_span_attributes(span, **attributes)
        try:
            yield span
        except Exception as e:
            record_exception(span, e)
            raise


def trace_step(name: str, **attrs):
    return trace_block(name, attributes=attrs if attrs else None)
