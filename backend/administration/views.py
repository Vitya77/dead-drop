import uuid

from django.db import transaction
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from administration import services
from core.dispatch import dispatch
from core.errors import ApiError
from core.pagination import paginate
from core.timeutils import iso
from identity.models import Account, AccountStatus
from identity.permissions import verified_account
from identity.serializers import StrictSerializer
from notifications import tasks


def require_admin(request: Request) -> Account:
    """Return the caller when they are an administrator.

    :param request: The incoming request.
    :returns: The administrator account.
    :raises ApiError: ``ADMIN_REQUIRED`` for non-administrators.
    """
    account = verified_account(request)
    if not account.is_admin:
        raise ApiError("ADMIN_REQUIRED")

    return account


def parse_id(raw: str) -> uuid.UUID:
    """Validate a UUID path parameter.

    :param raw: The path segment.
    :returns: The parsed UUID.
    :raises ApiError: ``MALFORMED_REQUEST`` for a non-UUID value.
    """
    try:
        return uuid.UUID(raw)
    except ValueError as exc:
        raise ApiError("MALFORMED_REQUEST", "Invalid id.") from exc


class SuspensionSerializer(StrictSerializer):
    """Body of a suspension request."""

    reason = serializers.CharField(min_length=3, max_length=500)


class SuspensionView(APIView):
    """Suspend or restore an account."""

    def put(self, request: Request, account_id: str) -> Response:
        """Suspend the account.

        :param request: The incoming request.
        :param account_id: The target account id.
        :returns: The account id and its status.
        """
        admin = require_admin(request)
        SuspensionSerializer(data=request.data).is_valid(raise_exception=True)
        target = services.suspend(admin, parse_id(account_id))

        return Response({"id": str(target.id), "status": target.status})

    def delete(self, request: Request, account_id: str) -> Response:
        """Restore the account.

        :param request: The incoming request.
        :param account_id: The target account id.
        :returns: 204.
        """
        admin = require_admin(request)
        services.restore(admin, parse_id(account_id))

        return Response(status=204)


class AccountListView(APIView):
    """Operational account metadata."""

    def get(self, request: Request) -> Response:
        """List accounts without any capsule content.

        :param request: The incoming request.
        :returns: A page of account metadata.
        """
        require_admin(request)
        queryset = Account.objects.exclude(status=AccountStatus.DELETED)
        status = request.query_params.get("status")
        if status:
            queryset = queryset.filter(status=status)

        page, cursor = paginate(queryset, "created_at", request)
        items = [
            {
                "id": str(a.id),
                "email": a.canonical_email,
                "displayName": a.display_name,
                "status": a.status,
                "isAdmin": a.is_admin,
                "createdAt": iso(a.created_at),
            }
            for a in page
        ]

        return Response({"items": items, "nextCursor": cursor})


class FailedEmailListView(APIView):
    """Email notices that need operator attention."""

    def get(self, request: Request) -> Response:
        """List failed email notices with status metadata and no message text.

        :param request: The incoming request.
        :returns: A page of failed notices.
        """
        require_admin(request)
        page, cursor = paginate(services.failed_emails(), "completed_at", request)
        items = [
            {
                "id": str(n.id),
                "kind": n.kind,
                "recipientEmail": n.recipient_email,
                "retryCycle": n.retry_cycle,
                "attempts": n.attempt_count,
                "failedAt": iso(n.completed_at),
                "errorCode": n.attempts.order_by("-attempt_number").values_list("error_code", flat=True).first(),
            }
            for n in page
        ]

        return Response({"items": items, "nextCursor": cursor})


class RetryEmailView(APIView):
    """Start a fresh retry cycle for a failed email."""

    def post(self, request: Request, notification_id: str) -> Response:
        """Retry the notice and wake a worker.

        :param request: The incoming request.
        :param notification_id: The failed notice id.
        :returns: Whether a new cycle started.
        """
        admin = require_admin(request)
        started = services.retry_email(admin, parse_id(notification_id))
        if started:
            transaction.on_commit(lambda: dispatch(tasks.relay_outbox))

        return Response({"started": started})
