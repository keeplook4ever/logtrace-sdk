"""
Request context middleware for logtrace-sdk.

Provides request context management:
- Extract or generate trace_id and span_id
- Bind request metadata to structured log context
- Return X-Request-ID in response headers
- Support custom context extraction (user_id, tenant_id, etc.)
- Integrate with OpenTelemetry and Sentry

Usage:
    from fastapi import FastAPI
    from logtrace.middleware import setup_request_context_middleware
    
    app = FastAPI()
    setup_request_context_middleware(app)
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable
from typing import Any

try:
    from fastapi import Request
    from starlette.middleware.base import BaseHTTPMiddleware
    from structlog.contextvars import bind_contextvars, clear_contextvars
    _FASTAPI_AVAILABLE = True
except ImportError:
    # FastAPI/Starlette not installed - middleware won't work
    Request = Any  # type: ignore[assignment, misc]
    BaseHTTPMiddleware = Any  # type: ignore[assignment, misc]
    bind_contextvars = None  # type: ignore[assignment]
    clear_contextvars = None  # type: ignore[assignment]
    _FASTAPI_AVAILABLE = False

REQUEST_ID_QUERY_KEYS = ("state",)
REQUEST_ID_HEADERS = ("X-Request-ID", "X-Request-Id")


def extract_request_id(request: Any) -> str:
    """
    Extract request_id from headers/query params, or generate a new one.

    Priority:
        1. Query parameters (state/request_id)
        2. Request headers (X-Request-ID, X-Request-Id)
        3. Generate new UUID v4

    Args:
        request: FastAPI request object

    Returns:
        Request ID string (UUID format)
    """
    for key in REQUEST_ID_QUERY_KEYS:
        value = request.query_params.get(key)
        if value and value.strip():  # Check for non-empty string
            return value.strip()

    for header in REQUEST_ID_HEADERS:
        header_value = request.headers.get(header)
        if header_value and header_value.strip():  # Check for non-empty string
            return header_value.strip()

    return f"req_{uuid.uuid4()}"


class RequestContextMiddleware(BaseHTTPMiddleware):
    """
    Request context middleware class.

    Features:
    - Extract or generate request_id
    - Bind request metadata to log context
    - Return X-Request-ID in response headers
    - Support custom context extraction (user_id, tenant_id, etc.)
    - Integrate with OpenTelemetry and Sentry
    """

    def __init__(
        self,
        app,
        logger_factory: Callable[[], Any] | None = None,
        custom_context_extractor: Callable[[Any], dict] | None = None,
        *,
        enable_opentelemetry: bool | None = None,
        enable_sentry: bool | None = None,
        response_request_id_header: str = "X-Request-ID",
    ):
        """
        Initialize request context middleware.

        Args:
        app: ASGI application instance
        logger_factory: Optional logger factory function (default: structlog.get_logger)
        custom_context_extractor: Optional function to extract extra context from request.
            This function should accept a Request object and return a dict of context fields.
            Example: lambda req: {"user_email": get_current_user_email()} if user else {}
        enable_opentelemetry: Enable OpenTelemetry integration (default: from LOGTRACE_ENABLE_OTEL env var or True)
        enable_sentry: Enable Sentry integration (default: from LOGTRACE_ENABLE_SENTRY env var or False)
        response_request_id_header: Response header name for request_id (default: "X-Request-ID")
        """
        if not _FASTAPI_AVAILABLE:
            raise ImportError(
                "RequestContextMiddleware requires fastapi and starlette. "
                "Install via: pip install fastapi "
                "or (recommended) pip install 'logtrace-sdk[fastapi]'"
            )

        super().__init__(app)
        # Import logger here to avoid circular imports
        if logger_factory is None:
            import structlog

            self.logger = structlog.get_logger(__name__)
        else:
            self.logger = logger_factory()
        self.custom_context_extractor = custom_context_extractor

        # Determine OpenTelemetry and Sentry enablement
        if enable_opentelemetry is None:
            enable_opentelemetry = os.getenv("LOGTRACE_ENABLE_OTEL", "true").lower() in ("true", "1", "yes")
        self.enable_opentelemetry = enable_opentelemetry

        if enable_sentry is None:
            enable_sentry = os.getenv("LOGTRACE_ENABLE_SENTRY", "false").lower() in ("true", "1", "yes")
        self.enable_sentry = enable_sentry

        self.response_request_id_header = response_request_id_header

    async def dispatch(self, request: Any, call_next: Any) -> Any:
        """
        Request context middleware processing logic.

        Responsibilities:
        1. Clear any previous context to prevent leakage
        2. Extract or generate request_id
        3. Bind request metadata to log context
        4. Process request
        5. Add response headers (X-Request-ID)

        Automatically integrates with:
        - structlog.contextvars (for context propagation)
        - OpenTelemetry (for trace context injection)
        - Sentry (for error tracking)
        """
        # Step 1: Clear any previous context to prevent leakage
        clear_contextvars()

        # Step 2: Extract or generate request_id
        request_id = extract_request_id(request)

        # Step 3: Build base context
        context = {
            "request_id": request_id,
        }

        # Step 4: Add custom context if provided
        if self.custom_context_extractor:
            try:
                custom_context = self.custom_context_extractor(request)
                if custom_context:
                    context.update(custom_context)
            except Exception as e:
                self.logger.warning(
                    "Failed to extract custom context",
                    error=str(e),
                    request_id=request_id,
                )

        # Step 5: Bind context to structlog
        bind_contextvars(**context)

        # Step 5.5: Bind context to observability tools (OpenTelemetry & Sentry)
        if self.enable_opentelemetry:
            try:
                from opentelemetry import trace

                from logtrace.tracing import add_span_attributes

                current_span = trace.get_current_span()
                add_span_attributes(
                    current_span,
                    request_id=request_id,
                    client_ip=(request.client.host if request.client else None),
                    user_agent=request.headers.get("user-agent"),
                    http_method=request.method,
                    http_route=request.url.path,
                )
            except Exception as exc:
                # Don't fail the request if span attribution fails
                self.logger.warning("Failed to add span attributes", error=str(exc))

        if self.enable_sentry:
            try:
                import sentry_sdk

                if request.client and request.client.host:
                    sentry_sdk.set_tag("client.ip", request.client.host)
                sentry_sdk.set_tag("request_id", request_id)
                sentry_sdk.set_tag("http.method", request.method)
                sentry_sdk.set_tag("http.route", request.url.path)
                sentry_sdk.set_context(
                    "request",
                    {
                        "url": str(request.url),
                        "path": request.url.path,
                        "method": request.method,
                        "query_params": dict(request.query_params),
                        "user_agent": request.headers.get("user-agent"),
                        "request_id": request_id,
                    },
                )
            except ImportError:
                # Sentry SDK not installed, skip silently
                pass
            except Exception as exc:
                self.logger.warning("Failed to bind Sentry context", error=str(exc))

        # Step 6: Process request
        response = await call_next(request)

        # Step 7: Add response headers
        response.headers[self.response_request_id_header] = request_id

        return response


def setup_request_context_middleware(
    app: Any,
    logger_factory: Callable[[], Any] | None = None,
    custom_context_extractor: Callable[[Any], dict] | None = None,
    *,
    enable_opentelemetry: bool | None = None,
    enable_sentry: bool | None = None,
    response_request_id_header: str = "X-Request-ID",
) -> None:
    """
    One-liner to attach logtrace request-context middleware to a FastAPI/Starlette app.

    Args:
        app: FastAPI or Starlette app instance
        logger_factory: Optional function returning a logger (structlog logger)
        custom_context_extractor: Optional function to extract extra context from request.
            This function should accept a Request object and return a dict of context fields.
            Example: lambda req: {"opt_user_email": get_current_user_email()} if user else {}
        enable_opentelemetry: If None, read LOGTRACE_ENABLE_OTEL env var (default: True)
        enable_sentry: If None, read LOGTRACE_ENABLE_SENTRY env var (default: False)
        response_request_id_header: Response header name for request_id (default: "X-Request-ID")

    Example:
        from fastapi import FastAPI
        from logtrace.middleware import setup_request_context_middleware

        app = FastAPI()
        
        # Extract user context from request
        def extract_user_context(request):
            # Your custom logic to get user info
            user = get_current_user(request)
            if user and hasattr(user, "email"):
                return {"opt_user_email": user.email}
            return {}
        
        setup_request_context_middleware(app, custom_context_extractor=extract_user_context)
    """
    if not _FASTAPI_AVAILABLE:
        raise ImportError(
            "setup_request_context_middleware requires fastapi and starlette. "
            "Install via: pip install fastapi "
            "or (recommended) pip install 'logtrace-sdk[fastapi]'"
        )

    # Determine OpenTelemetry and Sentry enablement
    if enable_opentelemetry is None:
        enable_opentelemetry = os.getenv("LOGTRACE_ENABLE_OTEL", "true").lower() in ("true", "1", "yes")
    if enable_sentry is None:
        enable_sentry = os.getenv("LOGTRACE_ENABLE_SENTRY", "false").lower() in ("true", "1", "yes")

    app.add_middleware(
        RequestContextMiddleware,
        logger_factory=logger_factory,
        custom_context_extractor=custom_context_extractor,
        enable_opentelemetry=enable_opentelemetry,
        enable_sentry=enable_sentry,
        response_request_id_header=response_request_id_header,
    )


__all__ = [
    "RequestContextMiddleware",
    "extract_request_id",
    "setup_request_context_middleware",
]

