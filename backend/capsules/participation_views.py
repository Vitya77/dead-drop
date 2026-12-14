import uuid

from django.db import transaction
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from capsules import participation, tasks
from core.dispatch import dispatch
from core.errors import ApiError
from core.timeutils import iso
from identity.permissions import verified_account
from identity.serializers import StrictSerializer


class ApprovalSerializer(StrictSerializer):
    """Body of an approval request."""

    activationId = serializers.UUIDField()


class ApprovalView(APIView):
    """Approve the current activation of a capsule."""

    def post(self, request: Request, approval_id: str) -> Response:
        """Record the caller's approval and request a prompt evaluation.

        :param request: The incoming request.
        :param approval_id: Approval assignment id from the path.
        :returns: The approval.
        """
        account = verified_account(request)
        body = ApprovalSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            assignment_id = uuid.UUID(approval_id)
        except ValueError as exc:
            raise ApiError("MALFORMED_REQUEST", "Invalid approval id.") from exc

        approval = participation.approve(account, assignment_id, body.validated_data["activationId"])
        capsule_id = str(approval.activation.capsule_id)
        transaction.on_commit(lambda: dispatch(tasks.evaluate_capsule, capsule_id))

        return Response(participation.approval_payload(approval))


class CheckInView(APIView):
    """Account-wide check-in."""

    def post(self, request: Request) -> Response:
        """Reset the inactivity baseline of every active owned capsule.

        :param request: The incoming request.
        :returns: The check-in time and affected capsule count.
        """
        account = verified_account(request)
        checked_in_at, affected = participation.check_in(account)

        return Response({"checkedInAt": iso(checked_in_at), "affectedCapsules": affected})
