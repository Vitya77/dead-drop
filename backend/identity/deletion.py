from django.db import transaction
from django.utils import timezone

from audit.services import RecoveryKind, record_audit, record_recovery
from capsules.constants import DELETION_PURGE_DELAY
from capsules.models import (
    ApproverAssignment,
    Approval,
    AssignmentStatus,
    Capsule,
    CapsuleState,
    GrantStatus,
    IdempotencyRecord,
    RecipientGrant,
)
from capsules.services import mark_deleted
from core.errors import ApiError
from identity.models import Account, AccountStatus, OneTimeToken
from identity.services import revoke_sessions
from notifications.models import Notification


def _remove_roles(email: str) -> None:
    """Erase the account's recipient and approver roles on other owners' capsules.

    :param email: The deleted account's canonical email.
    """
    for grant in RecipientGrant.objects.filter(canonical_email=email):
        grant.status = GrantStatus.REMOVED
        grant.removed_at = timezone.now()
        grant.canonical_email = None
        grant.save()
        record_recovery(RecoveryKind.ACCESS_REMOVED, capsule=grant.capsule_id, participant=grant.id)

    for assignment in ApproverAssignment.objects.filter(canonical_email=email):
        assignment.status = AssignmentStatus.REMOVED
        assignment.removed_at = timezone.now()
        assignment.canonical_email = None
        assignment.save()
        record_recovery(RecoveryKind.ACCESS_REMOVED, capsule=assignment.capsule_id, participant=assignment.id)


@transaction.atomic
def delete_account(account: Account, password: str) -> None:
    """Delete an account after a fresh credential check and erase its identity immediately.

    :param account: The verified caller.
    :param password: The caller's current password, proving recent verification.
    :raises ApiError: ``INVALID_CREDENTIALS`` when the password is wrong.
    """
    locked = Account.objects.select_for_update().get(pk=account.pk)
    if not locked.check_password(password):
        raise ApiError("INVALID_CREDENTIALS")

    email = locked.canonical_email
    owned = Capsule.objects.select_for_update().filter(owner=locked).exclude(state=CapsuleState.DELETED).order_by("pk")
    for capsule in owned:
        mark_deleted(capsule)

    _remove_roles(email)
    Approval.objects.filter(account=locked).delete()
    Notification.objects.filter(recipient_email=email).delete()
    OneTimeToken.objects.filter(account=locked).delete()
    IdempotencyRecord.objects.filter(account=locked).delete()
    revoke_sessions(locked.id)

    now = timezone.now()
    locked.status = AccountStatus.DELETED
    locked.canonical_email = None
    locked.password_hash = None
    locked.display_name = ""
    locked.deleted_at = now
    locked.purge_due_at = now + DELETION_PURGE_DELAY
    locked.save()
    record_audit("ACCOUNT_DELETED", locked.id, locked.id)
    record_recovery(RecoveryKind.ACCOUNT_DELETED, account=locked.id)
