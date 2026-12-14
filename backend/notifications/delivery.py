import smtplib
import uuid
from datetime import datetime

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from capsules.models import ApproverAssignment, AssignmentStatus, Capsule, CapsuleState, GrantStatus, RecipientGrant
from notifications.constants import (
    CLAIM_BATCH_SIZE,
    CLAIM_LEASE,
    EMAIL_MAX_ATTEMPTS,
    EMAIL_RETRY_DELAYS,
    SMTP_PERMANENT_MAX_CODE,
    SMTP_PERMANENT_MIN_CODE,
)
from notifications.models import Channel, EmailAttempt, Notification, NotificationKind, NotificationStatus
from notifications.templates import build_message


NEEDS_ACTIVE_CAPSULE = (
    NotificationKind.INVITATION,
    NotificationKind.APPROVAL_REQUEST,
    NotificationKind.INACTIVITY_WARNING,
)


class PermanentDeliveryError(Exception):
    """The SMTP server rejected the message for good."""


def transport_send(recipient: str, subject: str, body: str) -> None:
    """Hand a message to the configured SMTP server.

    :param recipient: Destination address.
    :param subject: Subject line.
    :param body: Plain-text body.
    :raises PermanentDeliveryError: for a permanent SMTP rejection.
    :raises Exception: for transient failures such as timeouts and refused connections.
    """
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [recipient], fail_silently=False)
    except smtplib.SMTPRecipientsRefused as exc:
        raise PermanentDeliveryError("recipients refused") from exc
    except smtplib.SMTPResponseException as exc:
        if SMTP_PERMANENT_MIN_CODE <= exc.smtp_code <= SMTP_PERMANENT_MAX_CODE:
            raise PermanentDeliveryError(f"smtp {exc.smtp_code}") from exc
        raise


def is_applicable(notification: Notification) -> bool:
    """Recheck that a queued notice still matters just before sending.

    :param notification: The queued email notice.
    :returns: ``False`` when its capsule was deleted, its activation ended or its recipient left.
    """
    if notification.capsule_id is None:
        return True

    capsule = Capsule.objects.filter(pk=notification.capsule_id).first()
    if capsule is None or capsule.state == CapsuleState.DELETED:
        return False
    if notification.kind in NEEDS_ACTIVE_CAPSULE and capsule.state != CapsuleState.ACTIVE:
        return False

    email = notification.recipient_email
    if notification.kind in (NotificationKind.INVITATION, NotificationKind.CAPSULE_RELEASED):
        return RecipientGrant.objects.filter(capsule=capsule, canonical_email=email, status=GrantStatus.INVITED).exists()
    if notification.kind == NotificationKind.APPROVAL_REQUEST:
        return ApproverAssignment.objects.filter(
            capsule=capsule, canonical_email=email, status=AssignmentStatus.DESIGNATED
        ).exists()

    return True


def _next_attempt_at(notification: Notification, attempt_number: int, now: datetime) -> datetime | None:
    """Pick the first retry slot still in the future, skipping slots missed during an outage.

    Slots are measured from the first attempt of the cycle, so a recovery makes one next
    attempt instead of bursting every missed slot.

    :param notification: The notice whose attempt just failed.
    :param attempt_number: Number of the attempt that failed, starting at 1.
    :param now: Server time.
    :returns: The next slot, or ``None`` when the cycle's last slot has passed.
    """
    slots = [notification.cycle_started_at + delay for delay in EMAIL_RETRY_DELAYS[attempt_number:]]
    upcoming = [slot for slot in slots if slot > now]

    return min(upcoming) if upcoming else None


def _attempt_count(notification: Notification) -> int:
    """Count the reserved attempts of the current retry cycle.

    :param notification: The notice.
    :returns: Attempts reserved so far.
    """
    return EmailAttempt.objects.filter(notification=notification, retry_cycle=notification.retry_cycle).count()


def _record_failure(notification: Notification, attempt: int, permanent: bool, now: datetime) -> None:
    """Schedule a retry or fail the notice after an unsuccessful or ambiguous attempt.

    :param notification: The locked notice.
    :param attempt: Number of the attempt that failed, starting at 1.
    :param permanent: Whether the failure is a permanent rejection.
    :param now: Server time.
    """
    notification.claim_token = None
    notification.lease_until = None
    next_attempt = None if permanent or attempt >= EMAIL_MAX_ATTEMPTS else _next_attempt_at(notification, attempt, now)
    if next_attempt is None:
        notification.status = NotificationStatus.FAILED
        notification.completed_at = now
    else:
        notification.status = NotificationStatus.PENDING
    notification.next_attempt_at = next_attempt
    notification.save()


def claim_due(now: datetime | None = None) -> list[tuple[uuid.UUID, uuid.UUID]]:
    """Reserve attempts for due notices so they can be sent outside the transaction.

    :param now: Server time; defaults to the current time.
    :returns: ``(notification_id, claim_token)`` pairs.
    """
    now = now or timezone.now()
    claimed: list[tuple[uuid.UUID, uuid.UUID]] = []
    with transaction.atomic():
        due = (
            Notification.objects.select_for_update(skip_locked=True)
            .filter(channel=Channel.EMAIL, status=NotificationStatus.PENDING, next_attempt_at__lte=now)
            .order_by("next_attempt_at", "id")[:CLAIM_BATCH_SIZE]
        )
        for notification in list(due):
            attempt = _attempt_count(notification) + 1
            if attempt > EMAIL_MAX_ATTEMPTS:
                _record_failure(notification, attempt, True, now)
                continue
            EmailAttempt.objects.create(notification=notification, retry_cycle=notification.retry_cycle, attempt_number=attempt)
            notification.status = NotificationStatus.IN_FLIGHT
            notification.claim_token = uuid.uuid4()
            notification.lease_until = now + CLAIM_LEASE
            notification.save()
            claimed.append((notification.id, notification.claim_token))

    return claimed


def recover_expired_claims(now: datetime | None = None) -> int:
    """Treat attempts whose lease expired as ambiguous failures that consumed their budget.

    :param now: Server time; defaults to the current time.
    :returns: Number of recovered notices.
    """
    now = now or timezone.now()
    recovered = 0
    with transaction.atomic():
        stale = Notification.objects.select_for_update(skip_locked=True).filter(
            channel=Channel.EMAIL, status=NotificationStatus.IN_FLIGHT, lease_until__lt=now
        )
        for notification in list(stale):
            attempt = _attempt_count(notification)
            EmailAttempt.objects.filter(
                notification=notification, retry_cycle=notification.retry_cycle, attempt_number=attempt
            ).update(finished_at=now, outcome="UNKNOWN", error_code="LEASE_EXPIRED")
            _record_failure(notification, attempt, False, now)
            recovered += 1

    return recovered


def _finish(notification_id: uuid.UUID, claim_token: uuid.UUID, outcome: str, error_code: str | None) -> None:
    """Persist an attempt's result if the claim is still held.

    :param notification_id: The notice id.
    :param claim_token: Token proving this worker owns the claim.
    :param outcome: ``ACCEPTED``, ``FAILED``, ``PERMANENT`` or ``SUPPRESSED``.
    :param error_code: Sanitized error class, if any.
    """
    now = timezone.now()
    with transaction.atomic():
        notification = Notification.objects.select_for_update().get(pk=notification_id)
        if notification.claim_token != claim_token or notification.status != NotificationStatus.IN_FLIGHT:
            return

        attempt = _attempt_count(notification)
        EmailAttempt.objects.filter(
            notification=notification, retry_cycle=notification.retry_cycle, attempt_number=attempt
        ).update(finished_at=now, outcome=outcome, error_code=error_code)
        if outcome in ("ACCEPTED", "SUPPRESSED"):
            notification.status = NotificationStatus.ACCEPTED if outcome == "ACCEPTED" else NotificationStatus.SUPPRESSED
            notification.completed_at = now
            notification.claim_token = None
            notification.lease_until = None
            notification.payload = {}
            notification.save()
            return

        _record_failure(notification, attempt, outcome == "PERMANENT", now)


def send_claimed(notification_id: uuid.UUID, claim_token: uuid.UUID) -> None:
    """Send one claimed notice and record the outcome.

    :param notification_id: The notice id.
    :param claim_token: Token proving this worker owns the claim.
    """
    notification = Notification.objects.get(pk=notification_id)
    if notification.claim_token != claim_token:
        return
    if not is_applicable(notification):
        _finish(notification_id, claim_token, "SUPPRESSED", None)
        return

    subject, body = build_message(notification)
    try:
        transport_send(notification.recipient_email, subject, body)
    except PermanentDeliveryError as exc:
        _finish(notification_id, claim_token, "PERMANENT", str(exc)[:40])
    except Exception as exc:
        _finish(notification_id, claim_token, "FAILED", type(exc).__name__[:40])
    else:
        _finish(notification_id, claim_token, "ACCEPTED", None)


def relay_outbox() -> int:
    """Send every due notice, claiming bounded batches until none remain.

    :returns: Number of send attempts made.
    """
    recover_expired_claims()
    sent = 0
    while True:
        claimed = claim_due()
        for notification_id, token in claimed:
            send_claimed(notification_id, token)
        sent += len(claimed)
        if len(claimed) < CLAIM_BATCH_SIZE:
            return sent


def start_retry_cycle(notification_id: uuid.UUID) -> bool:
    """Begin a fresh bounded retry cycle for a failed notice, deduplicated against in-flight work.

    :param notification_id: The failed notice id.
    :returns: Whether a new cycle was started.
    """
    now = timezone.now()
    with transaction.atomic():
        notification = Notification.objects.select_for_update().get(pk=notification_id)
        if notification.channel != Channel.EMAIL or notification.status != NotificationStatus.FAILED:
            return False

        notification.retry_cycle += 1
        notification.cycle_started_at = now
        notification.next_attempt_at = now
        notification.status = NotificationStatus.PENDING
        notification.completed_at = None
        notification.save()

    return True
