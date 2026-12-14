import uuid
from datetime import datetime
from typing import Any

from django.db import transaction
from django.utils import timezone

from capsules import policy
from capsules.constants import DELETION_PURGE_DELAY, MAX_ACTIVE_CAPSULES, MAX_PARTICIPANTS
from capsules.models import (
    Activation,
    ApproverAssignment,
    AssignmentStatus,
    Capsule,
    CapsuleState,
    ConditionType,
    GrantStatus,
    IdempotencyRecord,
    RecipientGrant,
    ReleaseCondition,
)
from audit.services import RecoveryKind, record_audit, record_recovery
from core.emails import canonicalize_email
from core.errors import ApiError
from identity.models import Account
from identity.services import is_valid_email
from notifications.models import NotificationKind
from notifications.services import create_notice, suppress_capsule_notices

EDITABLE_STATES = (CapsuleState.DRAFT, CapsuleState.PAUSED, CapsuleState.ACTIVE)


def lock_owner_and_capsule(owner: Account, capsule_id: uuid.UUID) -> Capsule:
    """Lock the owner's account row and then the capsule row, the global lock order.

    :param owner: The authenticated owner.
    :param capsule_id: The capsule to lock.
    :returns: The locked, non-deleted capsule owned by the caller.
    :raises ApiError: ``RESOURCE_NOT_FOUND`` for unknown, foreign or deleted capsules.
    """
    Account.objects.select_for_update().get(pk=owner.pk)
    capsule = Capsule.objects.select_for_update().filter(pk=capsule_id, owner=owner).first()
    if capsule is None or capsule.state == CapsuleState.DELETED:
        raise ApiError("RESOURCE_NOT_FOUND")

    return capsule


def get_owned(owner: Account, capsule_id: uuid.UUID) -> Capsule:
    """Fetch a non-deleted capsule owned by the caller.

    :param owner: The authenticated owner.
    :param capsule_id: The capsule id.
    :returns: The capsule.
    :raises ApiError: ``RESOURCE_NOT_FOUND`` for unknown, foreign or deleted capsules.
    """
    capsule = Capsule.objects.filter(pk=capsule_id, owner=owner).exclude(state=CapsuleState.DELETED).first()
    if capsule is None:
        raise ApiError("RESOURCE_NOT_FOUND")

    return capsule


def check_version(capsule: Capsule, if_match: str | None) -> None:
    """Enforce optimistic concurrency with the capsule's ETag.

    :param capsule: The locked capsule.
    :param if_match: Value of the ``If-Match`` header.
    :raises ApiError: ``PRECONDITION_REQUIRED`` when missing, ``VERSION_MISMATCH`` when stale.
    """
    if not if_match:
        raise ApiError("PRECONDITION_REQUIRED")
    if if_match != etag_for(capsule):
        raise ApiError("VERSION_MISMATCH", headers={"ETag": etag_for(capsule)})


def etag_for(capsule: Capsule) -> str:
    """Build the weak ETag for the capsule's current version.

    :param capsule: The capsule.
    :returns: The ETag header value.
    """
    return f'W/"capsule-{capsule.version}"'


def _normalize_emails(emails: list[str], field: str) -> list[str]:
    """Canonicalize, validate and de-duplicate a list of addresses.

    :param emails: Addresses as entered.
    :param field: JSON Pointer of the field, for error reporting.
    :returns: Distinct canonical addresses in first-seen order.
    :raises ApiError: ``VALIDATION_FAILED`` for an invalid address or more than ten distinct ones.
    """
    distinct = list(dict.fromkeys(canonicalize_email(email) for email in emails))
    invalid = [email for email in distinct if not is_valid_email(email)]
    if invalid or len(distinct) > MAX_PARTICIPANTS:
        raise ApiError(
            "VALIDATION_FAILED",
            errors=[{"field": field, "code": "INVALID", "message": "Provide up to 10 distinct valid emails."}],
        )

    return distinct


def _replace_recipients(capsule: Capsule, emails: list[str]) -> None:
    """Make the invited recipient set equal to the given addresses.

    A dismissed or removed grant is replaced by a new grant, as an explicit owner re-invitation.

    :param capsule: The locked capsule.
    :param emails: Desired distinct canonical addresses.
    """
    existing = {grant.canonical_email: grant for grant in capsule.recipients.all()}
    for email, grant in existing.items():
        if email not in emails or grant.status != GrantStatus.INVITED:
            grant.delete()
    kept = {email for email, grant in existing.items() if email in emails and grant.status == GrantStatus.INVITED}
    RecipientGrant.objects.bulk_create(
        [RecipientGrant(capsule=capsule, canonical_email=email) for email in emails if email not in kept]
    )


def _replace_approvers(capsule: Capsule, emails: list[str]) -> None:
    """Make the designated approver set equal to the given addresses.

    :param capsule: The locked capsule.
    :param emails: Desired distinct canonical addresses.
    """
    existing = {a.canonical_email: a for a in capsule.approvers.all()}
    for email, assignment in existing.items():
        if email not in emails or assignment.status != AssignmentStatus.DESIGNATED:
            assignment.delete()
    kept = {e for e, a in existing.items() if e in emails and a.status == AssignmentStatus.DESIGNATED}
    ApproverAssignment.objects.bulk_create(
        [ApproverAssignment(capsule=capsule, canonical_email=email) for email in emails if email not in kept]
    )


def _apply_policy(capsule: Capsule, changes: dict[str, Any]) -> None:
    """Merge policy changes into the capsule's stored conditions.

    :param capsule: The locked capsule.
    :param changes: Policy keys present in the request; ``None`` clears a value.
    :raises ApiError: ``POLICY_INCOMPLETE`` when a parameter is given for an unselected condition.
    """
    current = {c.type: c for c in capsule.conditions.all()}
    types = set(changes["conditions"]) if "conditions" in changes else set(current)
    if "operator" in changes:
        capsule.policy_operator = changes["operator"]

    release_at = changes["releaseAt"] if "releaseAt" in changes else getattr(current.get(ConditionType.DATE), "release_at", None)
    days = (
        changes["inactivityDays"]
        if "inactivityDays" in changes
        else getattr(current.get(ConditionType.INACTIVITY), "inactivity_days", None)
    )
    if (release_at is not None and ConditionType.DATE not in types) or (
        days is not None and ConditionType.INACTIVITY not in types
    ):
        raise ApiError("POLICY_INCOMPLETE", "A parameter was given for a condition that is not selected.")

    capsule.conditions.all().delete()
    ReleaseCondition.objects.bulk_create(
        [
            ReleaseCondition(
                capsule=capsule,
                type=kind,
                release_at=release_at if kind == ConditionType.DATE else None,
                inactivity_days=days if kind == ConditionType.INACTIVITY else None,
            )
            for kind in types
        ]
    )


def _apply_changes(capsule: Capsule, data: dict[str, Any]) -> None:
    """Write the provided fields onto a locked capsule.

    :param capsule: The locked capsule.
    :param data: Validated request fields that were actually sent.
    :raises ApiError: for invalid content, participants or policy.
    """
    if "message" in data:
        policy.validate_message_length(data["message"])
        capsule.message = data["message"]
    if "title" in data:
        capsule.title = data["title"]
    if "recipients" in data:
        _replace_recipients(capsule, _normalize_emails(data["recipients"], "/recipients"))
    if "approvers" in data:
        approvers = _normalize_emails(data["approvers"], "/approvers")
        if capsule.owner.canonical_email in approvers:
            raise ApiError("OWNER_CANNOT_APPROVE")
        _replace_approvers(capsule, approvers)
    if "policy" in data:
        _apply_policy(capsule, data["policy"])


def invalidate_activation(capsule: Capsule) -> None:
    """End the capsule's live activation, dropping its approvals and obsolete notices.

    :param capsule: The locked capsule.
    """
    live = capsule.activations.filter(invalidated_at__isnull=True).first()
    if live is None:
        return

    live.invalidated_at = timezone.now()
    live.save(update_fields=["invalidated_at"])
    live.approvals.all().delete()
    suppress_capsule_notices(capsule.id, live.id)


@transaction.atomic
def create_draft(owner: Account, data: dict[str, Any]) -> Capsule:
    """Create a private draft.

    :param owner: The verified owner.
    :param data: Validated request fields that were sent.
    :returns: The saved draft.
    """
    Account.objects.select_for_update().get(pk=owner.pk)
    capsule = Capsule.objects.create(owner=owner)
    _apply_changes(capsule, data)
    capsule.save()

    return capsule


@transaction.atomic
def update_capsule(owner: Account, capsule_id: uuid.UUID, data: dict[str, Any], if_match: str | None) -> Capsule:
    """Edit a capsule; editing an active one pauses it and invalidates its approvals.

    :param owner: The verified owner.
    :param capsule_id: The capsule id.
    :param data: Validated request fields that were sent.
    :param if_match: Value of the ``If-Match`` header.
    :returns: The updated capsule.
    :raises ApiError: ``CAPSULE_ALREADY_RELEASED``, ``PRECONDITION_REQUIRED``, ``VERSION_MISMATCH`` or a validation code.
    """
    capsule = lock_owner_and_capsule(owner, capsule_id)
    if capsule.state == CapsuleState.RELEASED:
        raise ApiError("CAPSULE_ALREADY_RELEASED")
    check_version(capsule, if_match)
    if not data:
        return capsule

    if capsule.state == CapsuleState.ACTIVE:
        invalidate_activation(capsule)
        capsule.state = CapsuleState.PAUSED
    _apply_changes(capsule, data)
    capsule.version += 1
    capsule.save()

    return capsule


def _ensure_slot(owner: Account) -> None:
    """Check the owner's active-capsule capacity; the account row must already be locked.

    :param owner: The owner whose account row is locked.
    :raises ApiError: ``ACTIVE_CAPSULE_LIMIT`` when 20 capsules are already active.
    """
    active = Capsule.objects.filter(owner=owner, state=CapsuleState.ACTIVE).count()
    if active >= MAX_ACTIVE_CAPSULES:
        raise ApiError("ACTIVE_CAPSULE_LIMIT")


def _notify_participants(capsule: Capsule, activation: Activation) -> None:
    """Record invitations and approval requests for the new activation.

    :param capsule: The activated capsule.
    :param activation: The new activation.
    """
    invitations = capsule.recipients.filter(status=GrantStatus.INVITED).exclude(canonical_email=capsule.owner.canonical_email)
    for grant in invitations:
        event = uuid.uuid5(activation.id, f"INVITATION:{grant.id}")
        create_notice(event, NotificationKind.INVITATION, grant.canonical_email, capsule.id, activation.id)

    if not capsule.conditions.filter(type=ConditionType.APPROVAL).exists():
        return
    for assignment in capsule.approvers.filter(status=AssignmentStatus.DESIGNATED):
        event = uuid.uuid5(activation.id, f"APPROVAL_REQUEST:{assignment.id}")
        create_notice(event, NotificationKind.APPROVAL_REQUEST, assignment.canonical_email, capsule.id, activation.id)


@transaction.atomic
def activate(owner: Account, capsule_id: uuid.UUID, if_match: str | None) -> Capsule:
    """Activate a draft or paused capsule after full validation.

    :param owner: The verified owner.
    :param capsule_id: The capsule id.
    :param if_match: Value of the ``If-Match`` header.
    :returns: The active capsule with a new activation.
    :raises ApiError: for state, version, capacity or policy problems.
    """
    capsule = lock_owner_and_capsule(owner, capsule_id)
    if capsule.state == CapsuleState.RELEASED:
        raise ApiError("CAPSULE_ALREADY_RELEASED")
    if capsule.state == CapsuleState.ACTIVE:
        raise ApiError("CAPSULE_ALREADY_ACTIVE")
    check_version(capsule, if_match)
    policy.validate_for_activation(capsule)
    _ensure_slot(owner)

    activation = Activation.objects.create(capsule=capsule, activated_at=timezone.now())
    capsule.state = CapsuleState.ACTIVE
    capsule.version += 1
    capsule.save()
    _notify_participants(capsule, activation)
    record_audit("ACTIVATION", owner.id, capsule.id)

    return capsule


@transaction.atomic
def pause(owner: Account, capsule_id: uuid.UUID) -> Capsule:
    """Pause an active capsule.

    :param owner: The verified owner.
    :param capsule_id: The capsule id.
    :returns: The paused capsule.
    :raises ApiError: ``CAPSULE_ALREADY_RELEASED`` or ``CAPSULE_NOT_ACTIVE``.
    """
    capsule = lock_owner_and_capsule(owner, capsule_id)
    if capsule.state == CapsuleState.RELEASED:
        raise ApiError("CAPSULE_ALREADY_RELEASED")
    if capsule.state != CapsuleState.ACTIVE:
        raise ApiError("CAPSULE_NOT_ACTIVE")

    invalidate_activation(capsule)
    capsule.state = CapsuleState.PAUSED
    capsule.version += 1
    capsule.save()

    return capsule


@transaction.atomic
def delete(owner: Account, capsule_id: uuid.UUID) -> None:
    """Delete an owned capsule immediately; content is purged by the retention job.

    Repeating the request for an already deleted capsule is a no-op.

    :param owner: The verified owner.
    :param capsule_id: The capsule id.
    :raises ApiError: ``RESOURCE_NOT_FOUND`` when the caller never owned it.
    """
    Account.objects.select_for_update().get(pk=owner.pk)
    capsule = Capsule.objects.select_for_update().filter(pk=capsule_id, owner=owner).first()
    if capsule is None:
        raise ApiError("RESOURCE_NOT_FOUND")
    if capsule.state != CapsuleState.DELETED:
        mark_deleted(capsule)


def mark_deleted(capsule: Capsule) -> None:
    """Delete a locked capsule: end access, cancel work and schedule the content purge.

    :param capsule: The locked, not yet deleted capsule.
    """
    invalidate_activation(capsule)
    now: datetime = timezone.now()
    capsule.state = CapsuleState.DELETED
    capsule.deleted_at = now
    capsule.purge_due_at = now + DELETION_PURGE_DELAY
    capsule.version += 1
    capsule.save()
    suppress_capsule_notices(capsule.id)
    IdempotencyRecord.objects.filter(resource_ref=capsule.id).delete()
    record_audit("CAPSULE_DELETED", capsule.owner_id, capsule.id)
    record_recovery(RecoveryKind.CAPSULE_DELETED, account=capsule.owner_id, capsule=capsule.id)
