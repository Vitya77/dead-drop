import uuid

from django.utils import timezone
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.errors import ApiError
from core.pagination import paginate
from core.timeutils import iso
from identity.permissions import verified_account
from notifications.models import Channel, Notification, NotificationStatus


def notification_item(notification: Notification) -> dict[str, object]:
    """Describe an in-app notice with generic content only.

    :param notification: The notice.
    :returns: The ``Notification`` payload.
    """
    return {
        "id": str(notification.id),
        "kind": notification.kind,
        "capsuleId": str(notification.capsule_id) if notification.capsule_id else None,
        "createdAt": iso(notification.created_at),
        "read": notification.read_at is not None,
    }


class NotificationListView(APIView):
    """In-app notices of the caller."""

    def get(self, request: Request) -> Response:
        """List available notices addressed to the caller's verified email.

        :param request: The incoming request.
        :returns: A page of notices, newest first.
        """
        account = verified_account(request)
        queryset = Notification.objects.filter(
            recipient_email=account.canonical_email, channel=Channel.IN_APP, status=NotificationStatus.AVAILABLE
        )
        unread = request.query_params.get("unread")
        if unread is not None:
            if unread not in ("true", "false"):
                raise ApiError("MALFORMED_REQUEST", "unread must be true or false.")
            queryset = queryset.filter(read_at__isnull=(unread == "true"))

        page, cursor = paginate(queryset, "created_at", request)

        return Response({"items": [notification_item(n) for n in page], "nextCursor": cursor})


class NotificationReadView(APIView):
    """Mark a notice as read."""

    def post(self, request: Request, notification_id: str) -> Response:
        """Mark one of the caller's notices as read.

        :param request: The incoming request.
        :param notification_id: The notice id from the path.
        :returns: 204; repeating is safe.
        """
        account = verified_account(request)
        try:
            identifier = uuid.UUID(notification_id)
        except ValueError as exc:
            raise ApiError("MALFORMED_REQUEST", "Invalid notification id.") from exc

        updated = Notification.objects.filter(
            pk=identifier, recipient_email=account.canonical_email, channel=Channel.IN_APP, read_at__isnull=True
        ).update(read_at=timezone.now())
        if not updated and not Notification.objects.filter(
            pk=identifier, recipient_email=account.canonical_email, channel=Channel.IN_APP
        ).exists():
            raise ApiError("RESOURCE_NOT_FOUND")

        return Response(status=204)
