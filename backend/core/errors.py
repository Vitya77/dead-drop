import logging
from typing import Any

from django.http import Http404
from rest_framework import exceptions
from rest_framework.response import Response

from core.constants import ERROR_CATALOG, ERROR_TYPE_BASE, PROBLEM_CONTENT_TYPE

logger = logging.getLogger(__name__)


class ApiError(Exception):
    """A domain error rendered as an RFC 9457 Problem Details response."""

    code: str
    detail: str | None
    errors: list[dict[str, str]]
    headers: dict[str, str]

    def __init__(
        self,
        code: str,
        detail: str | None = None,
        errors: list[dict[str, str]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        """Create an error for a catalogued code.

        :param code: Stable machine-readable code from the error catalog.
        :param detail: Explanation of this occurrence; must never contain capsule text.
        :param errors: Field-level problems for validation failures.
        :param headers: Extra response headers, for example ``ETag``.
        """
        super().__init__(code)
        self.code = code
        self.detail = detail
        self.errors = errors or []
        self.headers = headers or {}


def build_problem(
    request_path: str,
    trace_id: str,
    code: str,
    detail: str | None = None,
    errors: list[dict[str, str]] | None = None,
) -> Response:
    """Render a Problem Details response for a catalogued code.

    :param request_path: Path of the failed request, used as the ``instance``.
    :param trace_id: Correlation id of the failed request.
    :param code: Stable machine-readable code from the error catalog.
    :param detail: Explanation of this occurrence.
    :param errors: Field-level problems for validation failures.
    :returns: The response with ``application/problem+json`` content type.
    """
    status, title = ERROR_CATALOG[code]
    body: dict[str, Any] = {
        "type": f"{ERROR_TYPE_BASE}/{code.lower().replace('_', '-')}",
        "title": title,
        "status": status,
        "code": code,
        "instance": request_path,
        "traceId": trace_id,
    }
    if detail:
        body["detail"] = detail
    if errors:
        body["errors"] = errors

    return Response(body, status=status, content_type=PROBLEM_CONTENT_TYPE)


def flatten_validation_errors(detail: Any, prefix: str = "") -> list[dict[str, str]]:
    """Convert nested DRF validation detail into JSON Pointer field errors.

    :param detail: The ``ValidationError.detail`` structure.
    :param prefix: JSON Pointer of the enclosing object.
    :returns: One entry per leaf error.
    """
    if isinstance(detail, dict):
        nested = [flatten_validation_errors(v, f"{prefix}/{k}") for k, v in detail.items()]
        return [item for group in nested for item in group]
    if isinstance(detail, list):
        nested = [flatten_validation_errors(v, prefix) for v in detail]
        return [item for group in nested for item in group]

    return [{"field": prefix or "/", "code": str(detail.code).upper(), "message": str(detail)}]


def _resolve_code(exc: Exception) -> tuple[str, str | None, list[dict[str, str]]]:
    """Map an exception to a catalog code, detail and field errors.

    :param exc: The raised exception.
    :returns: Tuple of error code, optional detail and field errors.
    """
    if isinstance(exc, exceptions.ParseError):
        return "MALFORMED_REQUEST", None, []
    if isinstance(exc, exceptions.ValidationError):
        return "VALIDATION_FAILED", None, flatten_validation_errors(exc.detail)
    if isinstance(exc, (exceptions.NotAuthenticated, exceptions.AuthenticationFailed)):
        return "AUTHENTICATION_REQUIRED", None, []
    if isinstance(exc, exceptions.Throttled):
        return "RATE_LIMITED", None, []
    if isinstance(exc, (Http404, exceptions.NotFound)):
        return "RESOURCE_NOT_FOUND", None, []
    return "MALFORMED_REQUEST", str(exc.detail) if hasattr(exc, "detail") else None, []


def problem_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    """DRF exception handler producing Problem Details for every error.

    :param exc: The raised exception.
    :param context: DRF context containing the request.
    :returns: A problem response, or ``None`` to let Django produce a 500.
    """
    from rest_framework.views import exception_handler as drf_exception_handler

    request = context["request"]
    trace_id = getattr(request, "trace_id", "")

    if isinstance(exc, ApiError):
        response = build_problem(request.path, trace_id, exc.code, exc.detail, exc.errors)
        for name, value in exc.headers.items():
            response[name] = value
        return response

    if drf_exception_handler(exc, context) is None:
        logger.exception("Unhandled error trace_id=%s", trace_id)
        return build_problem(request.path, trace_id, "INTERNAL_ERROR")

    code, detail, errors = _resolve_code(exc)
    response = build_problem(request.path, trace_id, code, detail, errors)
    if isinstance(exc, exceptions.Throttled) and exc.wait:
        retry_after = int(exc.wait) + 1
        response["Retry-After"] = str(retry_after)
        response.data["retryAfter"] = retry_after

    return response
