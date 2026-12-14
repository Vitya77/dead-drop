import uuid
from typing import Any

from django.utils import timezone

from notifications.models import Channel, Notification, NotificationKind, NotificationStatus


def queue_email(
    event_id: uuid.UUID,
    kind: str,
    recipient_email: str,
    payload: dict[str, Any],
    capsule_id: uuid.UUID | None = None,
    activation_id: uuid.UUID | None = None,
) -> Notification:
    """Record one logical email notice in the outbox, once per event and recipient.

    :param event_id: Stable id of the domain event that caused the notice.
    :param kind: A ``NotificationKind`` value.
    :param recipient_email: Canonical address of the recipient.
    :param payload: Template name and values; never capsule text.
    :param capsule_id: Capsule the notice concerns, if any.
    :param activation_id: Activation the notice concerns, if any.
    :returns: The existing or newly created outbox row.
    """
    now = timezone.now()
    notification, _ = Notification.objects.get_or_create(
        event_id=event_id,
        recipient_email=recipient_email,
        channel=Channel.EMAIL,
        defaults={
            "kind": kind,
            "capsule_id": capsule_id,
            "activation_id": activation_id,
            "payload": payload,
            "status": NotificationStatus.PENDING,
            "cycle_started_at": now,
            "next_attempt_at": now,
        },
    )

    return notification


def queue_account_email(recipient_email: str, template: str, **values: str) -> Notification:
    """Queue a credential email such as verification or password reset.

    :param recipient_email: Canonical address of the account.
    :param template: Name of the email template.
    :param values: Template values, for example the raw one-time token.
    :returns: The outbox row.
    """
    return queue_email(
        uuid.uuid4(),
        NotificationKind.ACCOUNT_NOTICE,
        recipient_email,
        {"template": template, **values},
    )
