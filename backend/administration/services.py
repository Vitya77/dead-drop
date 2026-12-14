import uuid

from django.db import transaction
from django.db.models import Count, QuerySet

from audit.services import record_audit
from capsules.models import Capsule, CapsuleState
from capsules.services import invalidate_activation
from core.errors import ApiError
from identity.models import Account, AccountStatus
from identity.services import revoke_sessions
from notifications import delivery
from notifications.models import Channel, Notification, NotificationStatus


def _lock_target(target_id: uuid.UUID) -> Account:
    """Lock a live account row.

    :param target_id: The account to lock.
    :returns: The locked account.
    :raises ApiError: ``RESOURCE_NOT_FOUND`` for unknown or deleted accounts.
    """
    target = Account.objects.select_for_update().filter(pk=target_id).first()
    if target is None or target.status == AccountStatus.DELETED:
        raise ApiError("RESOURCE_NOT_FOUND")

    return target


@transaction.atomic
def suspend(admin: Account, target_id: uuid.UUID) -> Account:
    """Suspend an account: revoke sessions and pause its active capsules; repeating is safe.

    :param admin: The administrator performing the action.
    :param target_id: The account to suspend.
    :returns: The suspended account.
    :raises ApiError: ``ADMIN_REQUIRED`` when targeting oneself, ``RESOURCE_NOT_FOUND`` for unknown accounts.
    """
    if admin.id == target_id:
        raise ApiError("ADMIN_REQUIRED", "Administrators cannot suspend themselves.")

    target = _lock_target(target_id)
    if target.status == AccountStatus.SUSPENDED:
        return target

    target.status = AccountStatus.SUSPENDED
    target.save(update_fields=["status"])
    revoke_sessions(target.id)
    active = Capsule.objects.select_for_update().filter(owner=target, state=CapsuleState.ACTIVE).order_by("pk")
    for capsule in active:
        invalidate_activation(capsule)
        capsule.state = CapsuleState.PAUSED
        capsule.version += 1
        capsule.save()
    record_audit("ACCOUNT_SUSPENDED", admin.id, target.id)

    return target


@transaction.atomic
def restore(admin: Account, target_id: uuid.UUID) -> None:
    """Restore a suspended account without reactivating anything.

    :param admin: The administrator performing the action.
    :param target_id: The account to restore.
    :raises ApiError: ``ACCOUNT_NOT_SUSPENDED`` or ``RESOURCE_NOT_FOUND``.
    """
    target = _lock_target(target_id)
    if target.status != AccountStatus.SUSPENDED:
        raise ApiError("ACCOUNT_NOT_SUSPENDED")

    target.status = AccountStatus.ACTIVE if target.verified_at else AccountStatus.UNVERIFIED
    target.save(update_fields=["status"])
    record_audit("ACCOUNT_RESTORED", admin.id, target.id)


def failed_emails() -> QuerySet:
    """Query email notices whose automatic delivery failed.

    :returns: Failed email notices with their attempt counts.
    """
    return Notification.objects.filter(channel=Channel.EMAIL, status=NotificationStatus.FAILED).annotate(
        attempt_count=Count("attempts")
    )


@transaction.atomic
def retry_email(admin: Account, notification_id: uuid.UUID) -> bool:
    """Start a fresh bounded retry cycle for a failed email, audited and deduplicated.

    :param admin: The administrator performing the action.
    :param notification_id: The failed notice.
    :returns: Whether a new cycle started; ``False`` when the notice is not failed or already in flight.
    :raises ApiError: ``RESOURCE_NOT_FOUND`` for unknown notices.
    """
    if not Notification.objects.filter(pk=notification_id, channel=Channel.EMAIL).exists():
        raise ApiError("RESOURCE_NOT_FOUND")

    started = delivery.start_retry_cycle(notification_id)
    if started:
        record_audit("EMAIL_RETRY", admin.id, notification_id)

    return started
