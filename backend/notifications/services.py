import uuid
from typing import Any

from django.db import transaction
from django.utils import timezone

from core.dispatch import dispatch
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

    transaction.on_commit(_dispatch_relay)

    return notification


def _dispatch_relay() -> None:
    """Ask a worker to send due emails once the current transaction commits."""
    from notifications.tasks import relay_outbox

    dispatch(relay_outbox)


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


def create_notice(
    event_id: uuid.UUID,
    kind: str,
    recipient_email: str,
    capsule_id: uuid.UUID,
    activation_id: uuid.UUID | None = None,
    template: str | None = None,
) -> None:
    """Record the in-app and email notices of one event for one recipient.

    The notice never carries capsule text; both rows are unique per event and recipient.

    :param event_id: Stable id of the domain event.
    :param kind: A ``NotificationKind`` value.
    :param recipient_email: Canonical address of the recipient.
    :param capsule_id: Capsule the notice concerns.
    :param activation_id: Activation the notice concerns, if any.
    :param template: Email template name; defaults to the lower-cased kind.
    """
    Notification.objects.get_or_create(
        event_id=event_id,
        recipient_email=recipient_email,
        channel=Channel.IN_APP,
        defaults={
            "kind": kind,
            "capsule_id": capsule_id,
            "activation_id": activation_id,
            "status": NotificationStatus.AVAILABLE,
        },
    )
    queue_email(
        event_id,
        kind,
        recipient_email,
        {"template": template or kind.lower(), "capsuleId": str(capsule_id)},
        capsule_id,
        activation_id,
    )


def suppress_capsule_notices(
    capsule_id: uuid.UUID, activation_id: uuid.UUID | None = None, kinds: list[str] | None = None
) -> None:
    """Cancel unsent and unread notices that no longer apply.

    :param capsule_id: Capsule whose notices become obsolete.
    :param activation_id: Restrict to one activation; ``None`` suppresses every activation.
    :param kinds: Restrict to these notice kinds; ``None`` suppresses every kind.
    """
    obsolete = Notification.objects.filter(
        capsule_id=capsule_id,
        status__in=[NotificationStatus.PENDING, NotificationStatus.AVAILABLE],
    )
    if activation_id is not None:
        obsolete = obsolete.filter(activation_id=activation_id)
    if kinds is not None:
        obsolete = obsolete.filter(kind__in=kinds)

    obsolete.update(status=NotificationStatus.SUPPRESSED, completed_at=timezone.now())


def suppress_recipient_notices(capsule_id: uuid.UUID, recipient_email: str) -> None:
    """Cancel unsent and unread notices of one recipient on one capsule.

    :param capsule_id: The capsule the recipient left.
    :param recipient_email: Canonical address of the recipient.
    """
    Notification.objects.filter(
        capsule_id=capsule_id,
        recipient_email=recipient_email,
        status__in=[NotificationStatus.PENDING, NotificationStatus.AVAILABLE],
    ).update(status=NotificationStatus.SUPPRESSED, completed_at=timezone.now())
