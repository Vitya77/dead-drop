import uuid

from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from capsules import received, representation
from capsules.models import ApproverAssignment, AssignmentStatus, CapsuleState, GrantStatus
from capsules.views import parse_capsule_id
from core.errors import ApiError
from core.pagination import paginate
from identity.permissions import verified_account


class ReceivedListView(APIView):
    """Invitations of the caller as a recipient."""

    def get(self, request: Request) -> Response:
        """List invitations and released capsules without message previews.

        :param request: The incoming request.
        :returns: A page of invitation items.
        """
        account = verified_account(request)
        page, cursor = paginate(received.grants_for(account), "created_at", request)

        return Response({"items": [received.received_item(g) for g in page], "nextCursor": cursor})


class ReceivedContentView(APIView):
    """Read a released capsule as a recipient."""

    def get(self, request: Request, capsule_id: str) -> Response:
        """Return the released text; never cached.

        :param request: The incoming request.
        :param capsule_id: The capsule id from the path.
        :returns: The released content.
        """
        account = verified_account(request)
        content = received.read_content(account, parse_capsule_id(capsule_id))

        return Response(content, headers={"Cache-Control": "no-store"})


class ReceivedDetailView(APIView):
    """Recipient metadata for an invitation deep link; never includes content."""

    def get(self, request: Request, capsule_id: str) -> Response:
        """Return an invitation summary only to its verified recipient."""
        account = verified_account(request)
        grant = received.grants_for(account).filter(capsule_id=parse_capsule_id(capsule_id)).first()
        if grant is None:
            raise ApiError("RESOURCE_NOT_FOUND")

        return Response(received.received_item(grant), headers={"Cache-Control": "no-store"})


class DismissView(APIView):
    """Dismiss an invitation."""

    def post(self, request: Request, capsule_id: str) -> Response:
        """Dismiss the caller's invitation.

        :param request: The incoming request.
        :param capsule_id: The capsule id from the path.
        :returns: 204.
        """
        account = verified_account(request)
        received.leave(account, parse_capsule_id(capsule_id), GrantStatus.DISMISSED)

        return Response(status=204)


class RemoveAccessView(APIView):
    """Remove the caller's own access."""

    def post(self, request: Request, capsule_id: str) -> Response:
        """Remove the caller's access to a capsule.

        :param request: The incoming request.
        :param capsule_id: The capsule id from the path.
        :returns: 204.
        """
        account = verified_account(request)
        received.leave(account, parse_capsule_id(capsule_id), GrantStatus.REMOVED)

        return Response(status=204)


class ApprovalRequestListView(APIView):
    """Approval requests of the caller as a designated approver."""

    def get(self, request: Request) -> Response:
        """List current approval requests; never includes message text or title.

        :param request: The incoming request.
        :returns: Items with the assignment id, activation and whether the caller approved.
        """
        account = verified_account(request)
        assignments = ApproverAssignment.objects.select_related("capsule__owner").filter(
            canonical_email=account.canonical_email,
            status=AssignmentStatus.DESIGNATED,
            capsule__state=CapsuleState.ACTIVE,
            capsule__conditions__type="APPROVAL",
        )
        items = []
        for assignment in assignments:
            activation = assignment.capsule.activations.filter(invalidated_at__isnull=True).first()
            if activation is None:
                continue
            items.append(
                {
                    "approvalId": str(assignment.id),
                    "capsuleId": str(assignment.capsule_id),
                    "ownerDisplayName": received.owner_name(assignment.capsule),
                    "activationId": str(activation.id),
                    "approved": activation.approvals.filter(assignment=assignment).exists(),
                    "policy": representation.policy(assignment.capsule),
                    "approverCount": assignment.capsule.approvers.filter(status=AssignmentStatus.DESIGNATED).count(),
                }
            )

        return Response({"items": items})
