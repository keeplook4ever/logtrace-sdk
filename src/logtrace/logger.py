"""Structured logging configuration using structlog.

This module provides ELK-optimized structured logging with:
- JSON formatted output for easy parsing
- Automatic sensitive data masking
- Configurable log levels
- Third-party library noise reduction
- Standard library integration for compatibility
- Performance-optimized processor chain

Usage:
    # Auto-configured via environment variables (default behavior)
    # Set LOGTRACE_SERVICE_NAME, LOGTRACE_LOG_LEVEL, etc. to customize
    from logtrace.logger import get_logger
    logger = get_logger("my_module")
    logger.info("Hello", user_id=123)

    # Manual configuration (recommended for full control)
    from logtrace.logger import configure_logging, get_logger
    configure_logging(log_level="INFO", service_name="my-service")
    logger = get_logger("module")
    logger.info("Hello")

    # Advanced configuration
    configure_logging(
        log_level="DEBUG",
        service_name="api",
        environment="production",
        extra_context={"version": "1.0"},
        sensitive_keys=("password", "credit_card"),
        mask_fields=("body", "data"),
    )

Environment Variables (for auto-configuration):
    LOGTRACE_AUTO_CONFIGURE: Enable auto-configuration (default: "true")
    LOGTRACE_LOG_LEVEL: Log level (default: "INFO")
    LOGTRACE_SERVICE_NAME: Service name for log context
    LOGTRACE_ENVIRONMENT: Environment name (default: "production")
    LOGTRACE_DEBUG_MODE: Enable debug mode for verbose SQLAlchemy logs (default: "false")
"""

from __future__ import annotations

import json
import logging
import os
import sys
from collections.abc import Callable
from typing import Any

import structlog
from structlog.types import Processor

# ============================================================================
# Default Configurations (Internal)
# ============================================================================

_DEFAULT_SENSITIVE_KEYS = (
    # General authentication credentials
    "password",
    "passwd",
    "pwd",
    "secret",
    "api_key",
    "apikey",
    "auth_token",
    # OAuth 2.0 / OIDC specific tokens
    "token",
    "access_token",
    "refresh_token",
    "id_token",
    "id_token_hint",
    # OAuth 2.0 / OIDC specific codes and secrets
    "authorization_code",
    "code",
    "code_verifier",
    "code_challenge",
    "client_secret",
    # Session and authentication data
    "session_id",
    "session_token",
    "csrf_token",
    "platform_token",
)

_DEFAULT_LIBRARY_LOG_LEVELS = {
    "uvicorn": logging.ERROR,
    "uvicorn.access": logging.CRITICAL,
    "uvicorn.error": logging.ERROR,
    "sqlalchemy": logging.ERROR,
    "sqlalchemy.engine": logging.ERROR,
    "sqlalchemy.engine.Engine": logging.CRITICAL,
    "sqlalchemy.pool": logging.ERROR,
    "sqlalchemy.dialects": logging.ERROR,
    "sqlalchemy.orm": logging.CRITICAL,
    "alembic": logging.ERROR,
    "httpx": logging.WARNING,
    "httpcore": logging.WARNING,
    "asyncpg": logging.WARNING,
    "fastapi": logging.WARNING,
    "socketio": logging.WARNING,
    "socketio.server": logging.WARNING,
    "engineio": logging.WARNING,
    "engineio.server": logging.WARNING,
    "multipart": logging.WARNING,
    "charset_normalizer": logging.WARNING,
}

# ============================================================================
# Public API
# ============================================================================


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Get a structured logger for the application.

    Best practices:
    - Include 'event_type' field for filtering in log aggregation systems
    - Use consistent field names (user_id, client_id, etc.)
    - Add business context (operation, resource_id, etc.)

    Example:
        logger = get_logger("user_service")
        logger.info("User registered", event_type="user_registered", user_id=user.id)
        logger.error("Operation failed", event_type="error", exception=exc)
    """
    logger = structlog.get_logger(name)
    if name:
        logger = logger.bind(logger_name=name)
    return logger


# ============================================================================
# Structlog Processors (Internal)
# ============================================================================


def _create_service_context_processor(
    service_name: str | None = None,
    environment: str | None = None,
    extra_context: dict[str, Any] | None = None,
):
    """Create a processor that adds service context to log events.

    Purpose: Factory function to create a reusable context processor.
    Why needed: Allows different projects to inject their own context without modifying the core logger.

    Args:
        service_name: Name of the service (e.g., "api-server")
        environment: Environment name (e.g., "production", "development")
        extra_context: Additional context fields to add to every log

    Returns:
        A processor function that adds context to log events
    """

    def _add_service_context(logger, method_name, event_dict: dict[str, Any]) -> dict[str, Any]:
        """Add service context information to all log events."""
        if service_name:
            event_dict["service"] = service_name

        if environment:
            event_dict["environment"] = environment

        if extra_context:
            event_dict.update(extra_context)

        if hasattr(logger, "_context") and "logger_name" in logger._context:
            event_dict["logger"] = logger._context["logger_name"]

        return event_dict

    return _add_service_context


def _create_sensitive_data_masker(
    sensitive_keys: tuple[str, ...] = _DEFAULT_SENSITIVE_KEYS,
    mask_fields: tuple[str, ...] = ("body",),
):
    """Create a processor that masks sensitive data in log events.

    Purpose: Factory function to create a masking processor with custom sensitive keys.
    Why needed: Different projects may have different sensitive field names.

    Args:
        sensitive_keys: Tuple of field names to mask (case-insensitive)
        mask_fields: Tuple of event_dict fields to scan for sensitive data (default: ("body",))

    Returns:
        A processor function that masks sensitive data
    """

    def _mask_sensitive_fields(_, __, event_dict: dict[str, Any]) -> dict[str, Any]:
        """Mask sensitive information in log events."""
        sensitive_keys_lower = tuple(k.lower() for k in sensitive_keys)

        def _mask_data(data: Any) -> Any:
            """Recursively mask sensitive fields in nested data structures."""
            if isinstance(data, dict):
                masked_data = {}
                for key, value in data.items():
                    if isinstance(key, str) and key.lower() in sensitive_keys_lower:
                        masked_data[key] = "***MASKED***"
                    elif isinstance(value, dict | list):
                        masked_data[key] = _mask_data(value)
                    else:
                        masked_data[key] = value
                return masked_data
            elif isinstance(data, list):
                return [_mask_data(item) for item in data]
            return data

        # Mask configured fields that might contain sensitive data
        for field in mask_fields:
            if field in event_dict and event_dict[field] is not None:
                event_dict[field] = _mask_data(event_dict[field])

        return event_dict

    return _mask_sensitive_fields


def _create_opentelemetry_processor():
    """Create a processor that adds OpenTelemetry trace context to log events.

    Purpose: Automatically inject trace_id, span_id, and parent_span_id into logs.
    Why needed: Correlate logs with distributed traces in observability platforms like Jaeger, Zipkin, etc.

    Best practices:
    - Trace context is only added when a valid span is active
    - IDs are formatted as hex strings for consistency with OTLP standards
    - Parent span ID helps understand the span hierarchy

    Returns:
        A processor function that adds OpenTelemetry context to log events

    Raises:
        ImportError: If OpenTelemetry is not installed
    """
    from opentelemetry import trace

    def add_opentelemetry_context(logger, method_name, event_dict: dict[str, Any]) -> dict[str, Any]:
        """Add OpenTelemetry span context to log events.

        This works even for sampled-out spans as long as they have valid context.
        This is critical for log-to-trace correlation in production with sampling < 100%.
        """
        span = trace.get_current_span()
        ctx = span.get_span_context()

        # Only add trace context if context is valid (not if span is recording)
        # This ensures logs have trace_id even when the span is sampled out
        if not ctx.is_valid:
            return event_dict

        # Add trace context fields (formatted as hex for consistency)
        event_dict["trace_id"] = format(ctx.trace_id, "032x")
        event_dict["span_id"] = format(ctx.span_id, "016x")

        # Optionally add parent span ID if available
        parent = getattr(span, "parent", None)
        if parent:
            event_dict["parent_span_id"] = format(parent.span_id, "016x")

        return event_dict

    return add_opentelemetry_context


def _create_user_email_processor(
    user_context_extractor: Callable[[], dict[str, Any]] | None = None,
):
    """Create a processor that adds current user email to log events.

    Purpose: Automatically inject current logged-in user's email into logs.
    Why needed: Provides user context in logs for better traceability and debugging.

    Args:
        user_context_extractor: Optional function that returns a dict with user context fields.
            This function should return a dict (e.g., {"opt_user_email": "user@example.com"}).
            If None, the processor will be a no-op.

    Returns:
        A processor function that adds user email to log events
    """
    def add_user_email_context(logger, method_name, event_dict: dict[str, Any]) -> dict[str, Any]:
        """Add current user email to log events."""
        if user_context_extractor is None:
            return event_dict

        try:
            user_context = user_context_extractor()
            if user_context:
                event_dict.update(user_context)
        except Exception:
            # Silently skip if extraction fails
            pass

        return event_dict

    return add_user_email_context


def _create_traceback_suppressor():
    """Create a processor that suppresses verbose traceback strings in log messages.

    Purpose: Filters out logs where the event is a raw traceback string (starting with "Traceback").
    Why needed: Some libraries (uvicorn, asyncio) log raw tracebacks as text, bypassing our exception handlers.

    Returns:
        A processor that drops verbose traceback logs
    """

    def suppress_traceback_strings(logger, method_name, event_dict: dict[str, Any]) -> dict[str, Any]:
        """Drop log entries that are raw traceback strings."""
        event = event_dict.get("event", "")

        # If the event is a raw traceback string (starts with "Traceback (most recent call last):")
        # and doesn't have an exception field (meaning it wasn't formatted by our handler),
        # drop it to avoid log duplication
        if isinstance(event, str) and event.startswith("Traceback (most recent call last):"):
            # Only suppress if we don't already have structured exception info
            if "exception" not in event_dict:
                raise structlog.DropEvent

        return event_dict

    return suppress_traceback_strings


def _create_concise_exception_processor(max_frames: int = 3):
    """Create a processor that formats exceptions concisely for production logging.

    Purpose: Reduces exception log verbosity by limiting stack trace depth and removing redundant info.
    Why needed: Full tracebacks with deep library stacks can overwhelm logs; concise format highlights root cause.

    Best practices from structlog documentation:
    - Use this for production environments to reduce log volume
    - Captures exception type, message, and limited stack frames
    - Removes internal library frames to focus on application code
    - Replaces both format_exc_info and dict_tracebacks for cleaner output

    Args:
        max_frames: Maximum number of stack frames to include (default: 3)

    Returns:
        A processor function that formats exceptions concisely
    """
    import traceback

    def format_exception_concisely(logger, method_name, event_dict: dict[str, Any]) -> dict[str, Any]:
        """Format exception information in a concise, readable way."""
        exc_info = event_dict.pop("exc_info", None)

        if not exc_info:
            return event_dict

        # Handle the case where exc_info is True (extract from sys.exc_info())
        if exc_info is True:
            import sys

            exc_info = sys.exc_info()

        # Extract exception details
        exc_type, exc_value, exc_tb = exc_info

        if exc_type is None:
            return event_dict

        # Format exception type and message
        exception_data = {
            "type": exc_type.__name__,
            "message": str(exc_value),
        }

        # Extract limited stack frames
        if exc_tb:
            tb_list = traceback.extract_tb(exc_tb)

            # Filter out library frames, focus on application code
            app_frames = [frame for frame in tb_list if "/site-packages/" not in frame.filename]

            # Use app frames if available, otherwise use the last few frames from full trace
            frames_to_use = app_frames if app_frames else tb_list[-max_frames:]

            # Format frames concisely
            formatted_frames = [
                {
                    "file": frame.filename.split("/")[-1],  # Only filename, not full path
                    "line": frame.lineno,
                    "function": frame.name,
                }
                for frame in frames_to_use[-max_frames:]  # Limit to max_frames
            ]

            exception_data["frames"] = formatted_frames

            # Add the original error location (the actual line that raised the exception)
            if tb_list:
                last_frame = tb_list[-1]
                exception_data["location"] = f"{last_frame.filename}:{last_frame.lineno}"

        event_dict["exception"] = exception_data
        return event_dict

    return format_exception_concisely


def _create_otel_event_emitter(
    *,
    enabled: bool = True,
    info_requires_flag: bool = True,
    emit_levels: tuple[str, ...] = ("warning", "error", "critical"),
    flag_field: str = "otel_event",
    max_attr_value_len: int = 1024,
    max_attrs: int = 32,
):
    """Create a processor that emits OpenTelemetry span events from logs.

    Purpose: Automatically convert log entries to span events for better observability.
    Why needed: Enables correlation between logs and traces in observability platforms.

    Rules:
    - warning/error/critical: always emit (if span is recording)
    - info/debug: only emit when `otel_event=True` (configurable via info_requires_flag)

    Args:
        enabled: Whether to enable span event emission (default: True)
        info_requires_flag: Require explicit otel_event=True flag for info/debug logs (default: True)
        emit_levels: Log levels that should always emit span events (default: ("warning", "error", "critical"))
        flag_field: Field name to check for explicit event emission flag (default: "otel_event")
        max_attr_value_len: Maximum length for attribute values before truncation (default: 1024)
        max_attrs: Maximum number of attributes per span event (default: 32)

    Returns:
        A processor function that emits span events from logs
    """

    if not enabled:
        def noop(logger, method_name, event_dict):  # type: ignore
            return event_dict
        return noop

    emit_levels_set = set(emit_levels)

    try:
        from opentelemetry import trace
    except Exception:
        def noop(logger, method_name, event_dict):  # type: ignore
            return event_dict
        return noop

    def _safe_str(v: Any) -> str:
        try:
            if isinstance(v, (str, int, float, bool)):
                s = str(v)
            else:
                s = json.dumps(v, ensure_ascii=False, default=str)
        except Exception:
            s = str(v)

        if len(s) > max_attr_value_len:
            return s[: max_attr_value_len] + "...(truncated)"
        return s

    def emit(logger, method_name: str, event_dict: dict[str, Any]) -> dict[str, Any]:
        # Decide if this log should become a span event
        level = (event_dict.get("level") or "").lower()

        should_emit = False
        if level in emit_levels_set:
            should_emit = True
        elif not info_requires_flag:
            should_emit = True
        else:
            should_emit = bool(event_dict.get(flag_field, False))

        if not should_emit:
            return event_dict

        span = trace.get_current_span()
        if not span or not span.is_recording():
            return event_dict

        # Event name: prefer event_type; fallback to log event
        event_name = event_dict.get("event_type") or event_dict.get("event") or "log"

        # Build attributes (avoid huge payloads)
        attrs: dict[str, str] = {}

        # Keep a small stable set, but allow extra fields
        allow_keys = [
            "request_id", "trace_id", "span_id", "parent_span_id",
            "service", "environment", "logger", "logger_name",
            "event_type", "user_id", "tenant_id", "client_id",
            "http_method", "http_route", "status_code",
            "error", "exception",
        ]

        # First: allowlist keys if present
        for k in allow_keys:
            if k in event_dict and event_dict[k] is not None:
                attrs[k] = _safe_str(event_dict[k])

        # Second: include remaining keys (bounded)
        # But skip noisy/internal keys
        skip = {"event", "level", "timestamp", flag_field, "stack", "exc_info"}
        for k, v in event_dict.items():
            if k in attrs or k in skip:
                continue
            if v is None:
                continue
            attrs[k] = _safe_str(v)
            if len(attrs) >= max_attrs:
                break

        # Emit event
        try:
            span.add_event(str(event_name), attributes=attrs)
        except Exception:
            # Never break logging
            pass

        return event_dict

    return emit


# ============================================================================
# Configuration
# ============================================================================


def _get_library_log_levels_for_environment(debug_mode: bool = False) -> dict[str, int]:
    """Get library log levels based on environment.

    Purpose: Returns environment-specific log levels for third-party libraries.
    Why needed: Development needs verbose SQLAlchemy logs for debugging, production needs silence.

    Args:
        debug_mode: If True, enable verbose logging for SQLAlchemy (shows SQL queries)

    Returns:
        Dictionary mapping library names to log levels
    """
    base_levels = _DEFAULT_LIBRARY_LOG_LEVELS.copy()

    if debug_mode:
        # Development: show SQLAlchemy details for debugging
        base_levels.update(
            {
                "sqlalchemy.engine": logging.INFO,
                "sqlalchemy.pool": logging.INFO,
            }
        )

    return base_levels


def _get_safe_log_level(log_level_str: str, default: int = logging.INFO) -> int:
    """Convert log level string to logging level integer, with safe fallback.

    Purpose: Safely converts environment variable log levels to Python logging constants.
    Why needed: Prevents app crashes from invalid LOG_LEVEL config and supports both string/numeric formats.

    Args:
        log_level_str: Log level as string or numeric string
        default: Default log level if conversion fails

    Returns:
        Integer log level constant
    """
    if not log_level_str:
        return default

    # Handle numeric strings (e.g., "10", "20")
    if log_level_str.isdigit():
        return int(log_level_str)

    # Handle named levels (e.g., "DEBUG", "info") - case-insensitive
    return getattr(logging, log_level_str.upper(), default)


def _configure_library_loggers(
    handler: logging.Handler,
    library_levels: dict[str, int] | None = None,
) -> None:
    """Configure logging levels for third-party libraries.

    Purpose: Suppresses verbose logging from third-party libraries.
    Why needed: Prevents log flooding from chatty libraries while preserving important messages.

    Args:
        handler: Logging handler to attach to library loggers
        library_levels: Dict mapping library names to log levels (merges with defaults if provided)
    """
    # Start with defaults and merge with custom levels
    levels = _DEFAULT_LIBRARY_LOG_LEVELS.copy()
    if library_levels:
        levels.update(library_levels)

    for lib_name, level in levels.items():
        lib_logger = logging.getLogger(lib_name)
        lib_logger.handlers.clear()
        lib_logger.addHandler(handler)
        lib_logger.propagate = False
        lib_logger.setLevel(level)


def configure_logging(
    log_level: str | int = "INFO",
    service_name: str | None = None,
    environment: str | None = None,
    extra_context: dict[str, Any] | None = None,
    sensitive_keys: tuple[str, ...] = _DEFAULT_SENSITIVE_KEYS,
    mask_fields: tuple[str, ...] = ("body",),
    library_log_levels: dict[str, int] | None = None,
    custom_processors: list[Processor] | None = None,
    enable_opentelemetry: bool = True,
    concise_exceptions: bool = True,
    max_exception_frames: int = 3,
    enable_otel_log_events: bool = True,
    info_event_requires_flag: bool = True,
    user_context_extractor: Callable[[], dict[str, Any]] | None = None,
) -> None:
    """Configure structlog for ELK-optimized application logging.

    Purpose: Sets up the entire logging infrastructure with customizable options.
    Why needed: Provides a reusable logging setup that can be adapted to different projects.

    Args:
        log_level: Minimum log level (str like "INFO" or int like logging.INFO)
        service_name: Name of the service for log context
        environment: Environment name for log context (e.g., "production")
        extra_context: Additional fields to add to every log entry
        sensitive_keys: Tuple of field names to mask in logs
        mask_fields: Tuple of event_dict fields to scan for sensitive data (default: ("body",))
        library_log_levels: Custom log levels for third-party libraries
        custom_processors: Additional processors to insert before rendering
        enable_opentelemetry: Automatically inject OpenTelemetry trace context (default: True)
        concise_exceptions: Use concise exception formatting (default: True, recommended for production)
        max_exception_frames: Maximum stack frames to include when concise_exceptions=True (default: 3)
        enable_otel_log_events: Emit OpenTelemetry span events from logs (default: True)
        info_event_requires_flag: Require explicit otel_event=True flag for info/debug logs (default: True)
        user_context_extractor: Optional function that returns a dict with user context fields.
            This function should return a dict (e.g., {"opt_user_email": "user@example.com"}).
            Example: lambda: {"opt_user_email": get_current_user().email} if get_current_user() else {}
    """
    # Convert log level to int if string
    if isinstance(log_level, str):
        log_level = _get_safe_log_level(log_level)

    # Create configurable processors
    service_context_processor = _create_service_context_processor(
        service_name=service_name,
        environment=environment,
        extra_context=extra_context,
    )
    sensitive_data_masker = _create_sensitive_data_masker(
        sensitive_keys=sensitive_keys,
        mask_fields=mask_fields,
    )

    # Processors shared between structlog and stdlib logging
    shared_processors: list[Processor] = [
        _create_traceback_suppressor(),  # Drop verbose traceback strings (MUST be first!)
        structlog.contextvars.merge_contextvars,  # Merge context variables
        structlog.stdlib.add_log_level,  # Add log level name
        structlog.stdlib.ExtraAdder(),  # Add extra attributes from stdlib logging
        structlog.processors.TimeStamper(fmt="iso", utc=True),  # Add ISO timestamp
        service_context_processor,  # Add service metadata
        sensitive_data_masker,  # Mask sensitive data
    ]

    # Add user email processor if user_context_extractor is provided
    if user_context_extractor is not None:
        try:
            user_email_processor = _create_user_email_processor(user_context_extractor)
            shared_processors.append(user_email_processor)
        except Exception:
            # Skip if processor creation fails
            pass

    # Add OpenTelemetry processor if enabled
    if enable_opentelemetry:
        try:
            otel_processor = _create_opentelemetry_processor()
            shared_processors.append(otel_processor)
        except ImportError:
            # OpenTelemetry not installed, skip silently
            pass

    # Emit span events from logs (must be AFTER otel context processor ideally)
    shared_processors.append(
        _create_otel_event_emitter(
            enabled=enable_otel_log_events and enable_opentelemetry,
            info_requires_flag=info_event_requires_flag,
        )
    )

    # Add custom processors if provided
    if custom_processors:
        shared_processors.extend(custom_processors)

    # Configure exception formatting based on preference
    if concise_exceptions:
        # Use concise exception formatting (recommended for production)
        exception_processor = _create_concise_exception_processor(max_frames=max_exception_frames)
    else:
        # Use verbose exception formatting (useful for development/debugging)
        # Note: Using both format_exc_info and dict_tracebacks together creates redundant output
        exception_processor = structlog.processors.dict_tracebacks

    structlog.configure(
        processors=shared_processors
        + [
            structlog.processors.StackInfoRenderer(),  # Render stack info if present
            exception_processor,  # Format exception info
            structlog.dev.ConsoleRenderer(colors=False),  # Text format rendering (non-JSON, no colors)
        ],
        logger_factory=structlog.PrintLoggerFactory(),
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        cache_logger_on_first_use=True,  # Performance optimization
    )

    # Configure handler for stdlib logging integration
    # This handles logs from non-structlog sources (uvicorn, standard library, etc.)
    handler = logging.StreamHandler(sys.stdout)

    # Create full processor chain for foreign (stdlib) logs
    # Important: This ensures stdlib logs also get concise exception formatting
    foreign_processors = shared_processors + [
        structlog.processors.StackInfoRenderer(),
        exception_processor,  # Use the same exception processor as structlog
    ]

    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            processor=structlog.dev.ConsoleRenderer(colors=False),
            foreign_pre_chain=foreign_processors,
        )
    )

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(log_level)
    root_logger.propagate = False

    # Configure third-party library loggers
    _configure_library_loggers(handler, library_log_levels)


# ============================================================================
# Auto-configuration
# ============================================================================

# Automatically configure logger using environment variables.
# Users can also call configure_logging() manually for full control.
#
# Environment variables:
#   LOGTRACE_LOG_LEVEL: Log level (default: "INFO")
#   LOGTRACE_SERVICE_NAME: Service name for log context
#   LOGTRACE_ENVIRONMENT: Environment name (default: "production")
#   LOGTRACE_DEBUG_MODE: Enable debug mode for verbose SQLAlchemy logs (default: "false")
#   LOGTRACE_AUTO_CONFIGURE: Enable auto-configuration (default: "true")

_auto_configure_enabled = os.getenv("LOGTRACE_AUTO_CONFIGURE", "true").lower() in ("true", "1", "yes")

if _auto_configure_enabled:
    log_level = os.getenv("LOGTRACE_LOG_LEVEL", "INFO")
    service_name = os.getenv("LOGTRACE_SERVICE_NAME")
    environment = os.getenv("LOGTRACE_ENVIRONMENT", "prod")
    debug_mode = os.getenv("LOGTRACE_DEBUG_MODE", "false").lower() in ("true", "1", "yes")

    configure_logging(
        log_level=log_level,
        service_name=service_name,
        environment=environment,
        library_log_levels=_get_library_log_levels_for_environment(debug_mode=debug_mode),
        enable_opentelemetry=True,
        enable_otel_log_events=True,
        info_event_requires_flag=True,
    )
