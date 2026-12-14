import uuid
from typing import Any

from django.db import transaction
from django.utils import timezone

from capsules.models import Capsule, CapsuleState, GrantStatus, RecipientGrant
from audit.services import RecoveryKind, record_recovery
from core.errors import ApiError
from core.timeutils import iso
from identity.models import Account
from notifications.services import suppress_recipient_notices

VISIBLE_STATES = (CapsuleState.ACTIVE, CapsuleState.RELEASED)
ANONYMOUS_OWNER = "A Dead Drop user"


def owner_name(capsule: Capsule) -> str:
    """Return the name shown to recipients for a capsule's owner.

    :param capsule: The capsule with its owner loaded.
    :returns: The owner's display name or a neutral label; never the email.
    """
    return capsule.owner.display_name or ANONYMOUS_OWNER


def recipient_status(grant: RecipientGrant) -> str:
    """Describe what a recipient can currently do with a capsule.

    :param grant: The recipient grant with its capsule loaded.
    :returns: ``ACCESS_REMOVED``, ``AVAILABLE`` or ``LOCKED``.
    """
    if grant.status != GrantStatus.INVITED:
        return "ACCESS_REMOVED"

    return "AVAILABLE" if grant.capsule.state == CapsuleState.RELEASED else "LOCKED"


def grants_for(account: Account) -> Any:
    """Query the invitations of an account that may be shown.

    :param account: The verified caller.
    :returns: Grants on active or released capsules, with capsule and owner loaded.
    """
    return RecipientGrant.objects.select_related("capsule__owner", "capsule__release_event").filter(
        canonical_email=account.canonical_email, capsule__state__in=VISIBLE_STATES
    )


def received_item(grant: RecipientGrant) -> dict[str, Any]:
    """Describe an invitation without any message preview.

    :param grant: The recipient grant with its capsule loaded.
    :returns: The list item.
    """
    release = getattr(grant.capsule, "release_event", None)

    return {
        "capsuleId": str(grant.capsule_id),
        "ownerDisplayName": owner_name(grant.capsule),
        "status": recipient_status(grant),
        "invitedAt": iso(grant.created_at),
        "releasedAt": iso(release.released_at) if release else None,
    }


def read_content(account: Account, capsule_id: uuid.UUID) -> dict[str, Any]:
    """Return a released capsule's text to an eligible recipient.

    :param account: The verified caller.
    :param capsule_id: The capsule id.
    :returns: The ``ReleasedContent`` payload.
    :raises ApiError: ``RESOURCE_NOT_FOUND``, ``ACCESS_REMOVED`` or ``CAPSULE_LOCKED``.
    """
    grant = grants_for(account).filter(capsule_id=capsule_id).first()
    if grant is None:
        raise ApiError("RESOURCE_NOT_FOUND")
    if grant.status != GrantStatus.INVITED:
        raise ApiError("ACCESS_REMOVED")
    if grant.capsule.state != CapsuleState.RELEASED:
        raise ApiError("CAPSULE_LOCKED")

    capsule = grant.capsule

    return {
        "capsuleId": str(capsule.id),
        "title": capsule.title,
        "message": capsule.message,
        "releasedAt": iso(capsule.release_event.released_at),
        "ownerDisplayName": owner_name(capsule),
    }


@transaction.atomic
def leave(account: Account, capsule_id: uuid.UUID, status: str) -> None:
    """Dismiss an invitation or remove the caller's own access; repeating is safe.

    :param account: The verified caller.
    :param capsule_id: The capsule id.
    :param status: ``DISMISSED`` or ``REMOVED``.
    :raises ApiError: ``RESOURCE_NOT_FOUND`` when the caller has no grant.
    """
    grant = grants_for(account).select_for_update(of=("self",)).filter(capsule_id=capsule_id).first()
    if grant is None:
        raise ApiError("RESOURCE_NOT_FOUND")
    if grant.status != GrantStatus.INVITED:
        return

    grant.status = status
    grant.removed_at = timezone.now()
    grant.save(update_fields=["status", "removed_at"])
    suppress_recipient_notices(capsule_id, account.canonical_email)
    record_recovery(RecoveryKind.ACCESS_REMOVED, capsule=capsule_id, participant=grant.id)
