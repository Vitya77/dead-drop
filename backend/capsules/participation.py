import uuid
from typing import Any

from django.db import transaction
from django.utils import timezone

from capsules.engine import live_activation
from capsules.models import (
    Activation,
    Approval,
    ApproverAssignment,
    AssignmentStatus,
    Capsule,
    CapsuleState,
)
from audit.services import record_audit
from core.errors import ApiError
from core.timeutils import iso
from identity.models import Account
from notifications.models import NotificationKind
from notifications.services import suppress_capsule_notices


def _designated_assignment(account: Account, assignment_id: uuid.UUID) -> ApproverAssignment:
    """Find the assignment the caller is designated for.

    :param account: The locked, verified caller.
    :param assignment_id: Approval assignment id from the link.
    :returns: The assignment.
    :raises ApiError: ``RESOURCE_NOT_FOUND`` when unknown, ``NOT_DESIGNATED_APPROVER`` for another identity.
    """
    assignment = ApproverAssignment.objects.select_related("capsule").filter(pk=assignment_id).first()
    if assignment is None or assignment.capsule.state == CapsuleState.DELETED:
        raise ApiError("RESOURCE_NOT_FOUND")
    if assignment.canonical_email != account.canonical_email or assignment.status != AssignmentStatus.DESIGNATED:
        raise ApiError("NOT_DESIGNATED_APPROVER")

    return assignment


@transaction.atomic
def approve(account: Account, assignment_id: uuid.UUID, activation_id: uuid.UUID) -> Approval:
    """Record the caller's approval of the current activation; repeating returns the same approval.

    :param account: The verified caller.
    :param assignment_id: Approval assignment id from the link.
    :param activation_id: Activation the approver saw.
    :returns: The recorded approval.
    :raises ApiError: for unknown or foreign assignments, inactive capsules and stale activations.
    """
    Account.objects.select_for_update().get(pk=account.pk)
    assignment = _designated_assignment(account, assignment_id)
    capsule = Capsule.objects.select_for_update().get(pk=assignment.capsule_id)
    activation = live_activation(capsule)
    if capsule.state != CapsuleState.ACTIVE or activation is None:
        raise ApiError("CAPSULE_NOT_ACTIVE")
    if activation.id != activation_id:
        raise ApiError("ACTIVATION_STALE")

    approval, created = Approval.objects.get_or_create(activation=activation, assignment=assignment, account=account)
    if created:
        record_audit("APPROVAL", account.id, capsule.id)
    suppress_capsule_notices(capsule.id, activation.id, [NotificationKind.APPROVAL_REQUEST])

    return approval


def approval_payload(approval: Approval) -> dict[str, Any]:
    """Describe an approval for the API.

    :param approval: The approval.
    :returns: The ``Approval`` payload.
    """
    return {
        "approvalId": str(approval.assignment_id),
        "activationId": str(approval.activation_id),
        "approvedAt": iso(approval.approved_at),
    }


@transaction.atomic
def check_in(account: Account) -> tuple[Any, int]:
    """Reset inactivity for every active capsule of the account.

    :param account: The verified caller.
    :returns: The check-in instant and the number of affected active capsules.
    """
    locked = Account.objects.select_for_update().get(pk=account.pk)
    now = timezone.now()
    locked.last_check_in_at = now
    locked.save(update_fields=["last_check_in_at"])

    capsules = list(Capsule.objects.select_for_update().filter(owner=locked, state=CapsuleState.ACTIVE).order_by("pk"))
    for capsule in capsules:
        Activation.objects.filter(capsule=capsule, invalidated_at__isnull=True).update(
            warning_started_at=None, warning_event_id=None
        )
        suppress_capsule_notices(capsule.id, kinds=[NotificationKind.INACTIVITY_WARNING])

    record_audit("CHECK_IN", locked.id, locked.id)

    return now, len(capsules)
