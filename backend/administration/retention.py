import logging
from datetime import datetime, timedelta

from django.db.models import Model, QuerySet
from django.utils import timezone

from audit.models import AuditEvent
from capsules.models import Activation, Capsule, CapsuleState, IdempotencyRecord
from identity.models import OneTimeToken, Session
from notifications.models import Channel, Notification, NotificationStatus

logger = logging.getLogger(__name__)

PURGE_BATCH_SIZE = 50
RETENTION = timedelta(days=90)
TERMINAL_EMAIL = [NotificationStatus.ACCEPTED, NotificationStatus.FAILED, NotificationStatus.SUPPRESSED]


def purge_in_batches(queryset: QuerySet[Model]) -> int:
    """Delete rows 50 at a time, continuing until none remain.

    :param queryset: Rows that are past their retention deadline.
    :returns: Number of rows deleted.
    """
    deleted = 0
    while True:
        ids = list(queryset.values_list("pk", flat=True)[:PURGE_BATCH_SIZE])
        if not ids:
            return deleted
        queryset.model.objects.filter(pk__in=ids).delete()
        deleted += len(ids)


def purge_deleted_capsules(now: datetime) -> int:
    """Remove the content and relations of capsules whose purge deadline passed.

    :param now: Server time.
    :returns: Number of capsules purged.
    """
    due = Capsule.objects.filter(state=CapsuleState.DELETED, purge_due_at__lte=now)
    purged = 0
    while True:
        ids = list(due.values_list("pk", flat=True)[:PURGE_BATCH_SIZE])
        if not ids:
            return purged
        Notification.objects.filter(capsule_id__in=ids).delete()
        Capsule.objects.filter(pk__in=ids).delete()
        purged += len(ids)


def run_retention(now: datetime | None = None) -> dict[str, int]:
    """Apply every retention clock once, in bounded batches.

    :param now: Server time; defaults to the current time.
    :returns: Rows removed per retention class.
    """
    now = now or timezone.now()
    cutoff = now - RETENTION

    return {
        "capsules": purge_deleted_capsules(now),
        "inbox": purge_in_batches(Notification.objects.filter(channel=Channel.IN_APP, created_at__lt=cutoff)),
        "email_history": purge_in_batches(
            Notification.objects.filter(channel=Channel.EMAIL, status__in=TERMINAL_EMAIL, completed_at__lt=cutoff)
        ),
        "activations": purge_in_batches(
            Activation.objects.filter(invalidated_at__lt=cutoff, release_event__isnull=True)
        ),
        "audit": purge_in_batches(AuditEvent.objects.filter(occurred_at__lt=cutoff)),
        "sessions": purge_in_batches(Session.objects.filter(expires_at__lt=now)),
        "tokens": purge_in_batches(OneTimeToken.objects.filter(expires_at__lt=now)),
        "idempotency": purge_in_batches(IdempotencyRecord.objects.filter(expires_at__lt=now)),
    }
