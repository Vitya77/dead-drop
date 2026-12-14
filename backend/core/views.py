from django.db import connection
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.errors import ApiError


class HealthView(APIView):
    """Liveness and database reachability probe."""

    def get(self, request: Request) -> Response:
        """Report that the API can reach PostgreSQL.

        :param request: The incoming request.
        :returns: ``{"status": "ok"}`` when the database answers.
        :raises ApiError: ``SERVICE_UNAVAILABLE`` when the database is unreachable.
        """
        try:
            connection.ensure_connection()
        except Exception as exc:
            raise ApiError("SERVICE_UNAVAILABLE") from exc

        return Response({"status": "ok"})
