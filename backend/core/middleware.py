import uuid
from collections.abc import Callable

from django.http import HttpRequest, HttpResponse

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

        return response
