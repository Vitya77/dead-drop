import uuid
from collections.abc import Callable

from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse

from core.constants import TRACE_ID_HEADER
from core.context import trace_id_var


class TraceIdMiddleware:
    """Attach a correlation id to every request and echo it in the response."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        """Store the next handler in the chain.

        :param get_response: The next middleware or view.
        """
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        """Set ``request.trace_id`` and copy it to the response header.

        :param request: The incoming request.
        :returns: The downstream response with the trace id header.
        """
        request.trace_id = uuid.uuid4().hex
        trace_id_var.set(request.trace_id)
        response = self.get_response(request)
        response[TRACE_ID_HEADER] = request.trace_id
        if request.path.startswith("/api/v1/"):
            response.setdefault("Cache-Control", "private, no-store")

        return response


class MaintenanceMiddleware:
    """Answer 503 for everything except health and ops while a restore is being reconciled."""

    OPEN_PREFIXES = ("/api/v1/health", "/api/v1/ops/")

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        """Store the next handler in the chain.

        :param get_response: The next middleware or view.
        """
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        """Short-circuit requests in maintenance mode.

        :param request: The incoming request.
        :returns: A Problem Details 503, or the downstream response.
        """
        if settings.MAINTENANCE_MODE and not request.path.startswith(self.OPEN_PREFIXES):
            body = {"type": "about:blank", "title": "Service unavailable", "status": 503, "code": "SERVICE_UNAVAILABLE"}
            return JsonResponse(body, status=503, content_type="application/problem+json")

        return self.get_response(request)
