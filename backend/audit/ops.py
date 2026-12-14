import hmac
from datetime import datetime
from typing import Any

from django.conf import settings
from django.utils import timezone
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from audit.models import Heartbeat
from core.constants import BACKUP_STALE_SECONDS, HEARTBEAT_STALE_SECONDS
from core.errors import ApiError
from core.timeutils import iso
from notifications.models import Channel, Notification, NotificationStatus


def _age(name: str, now: datetime) -> dict[str, Any]:
    """Describe how long ago a background duty last completed.

    :param name: Heartbeat name.
    :param now: Server time.
    :returns: Last run instant and its age in seconds, both ``None`` when never run.
    """
    beat = Heartbeat.objects.filter(name=name).first()

    return {
        "lastRunAt": iso(beat.at) if beat else None,
        "ageSeconds": int((now - beat.at).total_seconds()) if beat else None,
    }


class OpsStatusView(APIView):
    """Read-only operational signals for external monitoring; carries no capsule data."""

    authentication_classes: list = []
    throttle_classes: list = []

    def get(self, request: Request) -> Response:
        """Report scheduler progress, backlog age, failed emails and backup age.

        :param request: The incoming request, authorized by the ``X-Ops-Token`` header.
        :returns: The status document.
        :raises ApiError: ``RESOURCE_NOT_FOUND`` when ops access is disabled or the token is wrong.
        """
        token = request.headers.get("X-Ops-Token", "")
        if not settings.OPS_TOKEN or not hmac.compare_digest(token, settings.OPS_TOKEN):
            raise ApiError("RESOURCE_NOT_FOUND")

        now = timezone.now()
        oldest = (
            Notification.objects.filter(channel=Channel.EMAIL, status=NotificationStatus.PENDING, next_attempt_at__lte=now)
            .order_by("next_attempt_at")
            .values_list("next_attempt_at", flat=True)
            .first()
        )
        evaluation = _age("evaluation", now)
        backup = _age("backup", now)

        return Response(
            {
                "evaluation": evaluation,
                "outbox": _age("outbox", now),
                "backup": backup,
                "oldestPendingWorkSeconds": int((now - oldest).total_seconds()) if oldest else 0,
                "failedEmails": Notification.objects.filter(channel=Channel.EMAIL, status=NotificationStatus.FAILED).count(),
                "maintenanceMode": settings.MAINTENANCE_MODE,
                "healthy": {
                    "evaluation": evaluation["ageSeconds"] is not None and evaluation["ageSeconds"] <= HEARTBEAT_STALE_SECONDS,
                    "backup": backup["ageSeconds"] is not None and backup["ageSeconds"] <= BACKUP_STALE_SECONDS,
                },
            }
        )
