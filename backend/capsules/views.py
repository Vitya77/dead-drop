import uuid
from typing import Any

from rest_framework.parsers import JSONParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from audit.models import AuditEvent
from capsules import representation, services
from capsules.idempotency import Result, fingerprint, run_idempotent
from capsules.models import Capsule, CapsuleState
from capsules.serializers import CapsuleWriteSerializer
from core.errors import ApiError
from core.pagination import paginate
from core.timeutils import iso
from identity.models import Account
from identity.permissions import verified_account
from notifications.models import Channel, Notification


class MergePatchParser(JSONParser):
    """Parser for JSON Merge Patch bodies."""

    media_type = "application/merge-patch+json"


def to_response(result: Result) -> Response:
    """Turn an executed or replayed result into an HTTP response.

    :param result: ``(status, body, headers)``.
    :returns: The response.
    """
    status, body, headers = result

    return Response(body, status=status, headers=headers)


def capsule_result(status: int, capsule: Capsule, extra_headers: dict[str, str] | None = None) -> Result:
    """Build the result tuple for a capsule response.

    :param status: HTTP status code.
    :param capsule: The capsule to describe.
    :param extra_headers: Headers besides the ETag.
    :returns: ``(status, body, headers)``.
    """
    headers = {"ETag": services.etag_for(capsule), **(extra_headers or {})}

    return status, representation.detail(capsule), headers


def parse_capsule_id(raw: str) -> uuid.UUID:
    """Validate a capsule id path parameter.

    :param raw: The path segment.
    :returns: The parsed UUID.
    :raises ApiError: ``MALFORMED_REQUEST`` for a non-UUID value.
    """
    try:
        return uuid.UUID(raw)
    except ValueError as exc:
        raise ApiError("MALFORMED_REQUEST", "Invalid capsule id.") from exc


def validated_write(request: Request) -> dict[str, Any]:
    """Validate a create or edit body and keep only the fields that were sent.

    :param request: The incoming request.
    :returns: The validated fields.
    """
    serializer = CapsuleWriteSerializer(data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)

    return dict(serializer.validated_data)


class CapsuleListView(APIView):
    """List and create owned capsules."""

    def get(self, request: Request) -> Response:
        """List the caller's non-deleted capsules, newest first.

        :param request: The incoming request.
        :returns: A page of summaries.
        """
        owner = verified_account(request)
        queryset = Capsule.objects.filter(owner=owner).exclude(state=CapsuleState.DELETED)
        state = request.query_params.get("state")
        if state:
            if state not in CapsuleState.values or state == CapsuleState.DELETED:
                raise ApiError("MALFORMED_REQUEST", "Unknown state.")
            queryset = queryset.filter(state=state)

        page, cursor = paginate(queryset, "updated_at", request)

        return Response({"items": [representation.summary(c) for c in page], "nextCursor": cursor})

    def post(self, request: Request) -> Response:
        """Create a draft, replaying the original result for a repeated idempotency key.

        :param request: The incoming request.
        :returns: 201 with the new capsule.
        """
        owner = verified_account(request)
        data = validated_write(request)
        request_hash = fingerprint("POST", request.path, request.data, None)

        def action() -> tuple[Result, uuid.UUID]:
            """Create the draft and describe it.

            :returns: The response result and the new capsule id.
            """
            capsule = services.create_draft(owner, data)
            location = {"Location": f"/api/v1/capsules/{capsule.id}"}
            return capsule_result(201, capsule, location), capsule.id

        result = run_idempotent(owner, request.headers.get("Idempotency-Key"), "createDraft", request_hash, action)

        return to_response(result)


class CapsuleDetailView(APIView):
    """Read, edit and delete one owned capsule."""

    parser_classes = [JSONParser, MergePatchParser]

    def get(self, request: Request, capsule_id: str) -> Response:
        """Return an owned capsule.

        :param request: The incoming request.
        :param capsule_id: The capsule id from the path.
        :returns: The capsule with its ETag.
        """
        owner = verified_account(request)
        capsule = services.get_owned(owner, parse_capsule_id(capsule_id))

        return to_response(capsule_result(200, capsule))

    def patch(self, request: Request, capsule_id: str) -> Response:
        """Edit a capsule before release.

        :param request: The incoming request.
        :param capsule_id: The capsule id from the path.
        :returns: The updated capsule.
        """
        owner = verified_account(request)
        data = validated_write(request)
        capsule = services.update_capsule(owner, parse_capsule_id(capsule_id), data, request.headers.get("If-Match"))

        return to_response(capsule_result(200, capsule))

    def delete(self, request: Request, capsule_id: str) -> Response:
        """Delete an owned capsule; repeating is safe.

        :param request: The incoming request.
        :param capsule_id: The capsule id from the path.
        :returns: 204.
        """
        owner = verified_account(request)
        services.delete(owner, parse_capsule_id(capsule_id))

        return Response(status=204)


class ActivateView(APIView):
    """Activate a capsule."""

    def post(self, request: Request, capsule_id: str) -> Response:
        """Validate and activate, replaying the original result for a repeated key.

        :param request: The incoming request.
        :param capsule_id: The capsule id from the path.
        :returns: The active capsule.
        """
        owner: Account = verified_account(request)
        identifier = parse_capsule_id(capsule_id)
        services.get_owned(owner, identifier)
        if_match = request.headers.get("If-Match")
        request_hash = fingerprint("POST", request.path, request.data, if_match)

        def action() -> tuple[Result, uuid.UUID]:
            """Activate the capsule and describe it.

            :returns: The response result and the capsule id.
            """
            capsule = services.activate(owner, identifier, if_match)
            return capsule_result(200, capsule), capsule.id

        result = run_idempotent(owner, request.headers.get("Idempotency-Key"), "activateCapsule", request_hash, action)

        return to_response(result)


class PauseView(APIView):
    """Pause an active capsule."""

    def post(self, request: Request, capsule_id: str) -> Response:
        """Pause the capsule.

        :param request: The incoming request.
        :param capsule_id: The capsule id from the path.
        :returns: The paused capsule.
        """
        owner = verified_account(request)
        capsule = services.pause(owner, parse_capsule_id(capsule_id))

        return to_response(capsule_result(200, capsule))


class HistoryView(APIView):
    """Metadata history and email status of an owned capsule."""

    def get(self, request: Request, capsule_id: str) -> Response:
        """List capsule events and the separate delivery status of its emails.

        :param request: The incoming request.
        :param capsule_id: The capsule id from the path.
        :returns: Events newest first and email statuses; no message text.
        """
        owner = verified_account(request)
        capsule = services.get_owned(owner, parse_capsule_id(capsule_id))
        events = AuditEvent.objects.filter(object_ref=capsule.id).order_by("-occurred_at")[:100]
        emails = Notification.objects.filter(capsule_id=capsule.id, channel=Channel.EMAIL).order_by("-created_at")[:100]

        return Response(
            {
                "events": [{"type": e.event_type, "at": iso(e.occurred_at), "outcome": e.outcome} for e in events],
                "emails": [
                    {"kind": n.kind, "recipient": n.recipient_email, "status": n.status, "retryCycle": n.retry_cycle}
                    for n in emails
                ],
            }
        )
