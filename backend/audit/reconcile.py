from collections import Counter

from django.db import transaction
from django.utils import timezone

from audit.models import RecoveryKind, RecoveryRecord
from capsules.constants import DELETION_PURGE_DELAY
from capsules.models import (
    Activation,
    ApproverAssignment,
    AssignmentStatus,
    Capsule,
    CapsuleState,
    GrantStatus,
    RecipientGrant,
    ReleaseEvent,
)
from identity.models import Account, AccountStatus
from identity.services import revoke_sessions
from notifications.services import suppress_capsule_notices


def _delete_capsule(record: RecoveryRecord) -> bool:
    """Re-apply a capsule deletion that a restored snapshot may have lost.

    :param record: The ``CAPSULE_DELETED`` evidence.
    :returns: Whether a capsule had to be changed.
    """
    capsule = Capsule.objects.select_for_update().filter(pk=record.capsule_ref).exclude(state=CapsuleState.DELETED).first()
    if capsule is None:
        return False

    Activation.objects.filter(capsule=capsule, invalidated_at__isnull=True).update(invalidated_at=record.occurred_at)
    capsule.state = CapsuleState.DELETED
    capsule.deleted_at = record.occurred_at
    capsule.purge_due_at = record.occurred_at + DELETION_PURGE_DELAY
    capsule.save()
    suppress_capsule_notices(capsule.id)

    return True


def _delete_account(record: RecoveryRecord) -> bool:
    """Re-apply an account deletion so a restored snapshot cannot revive the identity.

    :param record: The ``ACCOUNT_DELETED`` evidence.
    :returns: Whether an account had to be changed.
    """
    account = Account.objects.select_for_update().filter(pk=record.account_ref).exclude(status=AccountStatus.DELETED).first()
    if account is None:
        return False

    revoke_sessions(account.id)
    account.status = AccountStatus.DELETED
    account.canonical_email = None
    account.password_hash = None
    account.deleted_at = record.occurred_at
    account.save()
    for capsule in Capsule.objects.select_for_update().filter(owner=account).exclude(state=CapsuleState.DELETED):
        Activation.objects.filter(capsule=capsule, invalidated_at__isnull=True).update(invalidated_at=record.occurred_at)
        capsule.state = CapsuleState.DELETED
        capsule.deleted_at = record.occurred_at
        capsule.purge_due_at = record.occurred_at + DELETION_PURGE_DELAY
        capsule.save()

    return True


def _remove_access(record: RecoveryRecord) -> bool:
    """Re-apply the removal of one grant or assignment.

    :param record: The ``ACCESS_REMOVED`` evidence naming the participant row.
    :returns: Whether a row had to be changed.
    """
    now = timezone.now()
    grants = RecipientGrant.objects.filter(pk=record.participant_ref).exclude(status=GrantStatus.REMOVED)
    changed = grants.update(status=GrantStatus.REMOVED, removed_at=now)
    assignments = ApproverAssignment.objects.filter(pk=record.participant_ref).exclude(status=AssignmentStatus.REMOVED)
    changed += assignments.update(status=AssignmentStatus.REMOVED, removed_at=now)

    return bool(changed)


def _restore_release(record: RecoveryRecord) -> bool:
    """Keep a known release released without creating any new notices.

    A capsule whose data is absent stays absent, which denies access instead of reconstructing it.

    :param record: The ``RELEASE_COMMITTED`` evidence.
    :returns: Whether a capsule had to be changed.
    """
    capsule = Capsule.objects.select_for_update().filter(pk=record.capsule_ref).first()
    if capsule is None or capsule.state in (CapsuleState.RELEASED, CapsuleState.DELETED):
        return False
    activation = Activation.objects.filter(pk=record.activation_ref, capsule=capsule).first()
    if activation is None:
        return False

    ReleaseEvent.objects.get_or_create(
        capsule=capsule, defaults={"id": record.event_ref, "activation": activation, "released_at": record.occurred_at}
    )
    capsule.state = CapsuleState.RELEASED
    capsule.save()

    return True


HANDLERS = {
    RecoveryKind.CAPSULE_DELETED: _delete_capsule,
    RecoveryKind.ACCOUNT_DELETED: _delete_account,
    RecoveryKind.ACCESS_REMOVED: _remove_access,
    RecoveryKind.RELEASE_COMMITTED: _restore_release,
}


@transaction.atomic
def reconcile() -> Counter[str]:
    """Apply all protected recovery evidence idempotently to the current database.

    Run with maintenance mode on, after a restore and before reopening the API or evaluation.

    :returns: Number of rows changed per evidence kind.
    """
    changed: Counter[str] = Counter()
    for record in RecoveryRecord.objects.order_by("occurred_at", "id"):
        if HANDLERS[record.kind](record):
            changed[record.kind] += 1

    return changed
