import uuid

from django.db import models


class NotificationKind(models.TextChoices):
    """Category of a notice, matching the API contract."""

    INVITATION = "INVITATION"
    APPROVAL_REQUEST = "APPROVAL_REQUEST"
    INACTIVITY_WARNING = "INACTIVITY_WARNING"
    CAPSULE_RELEASED = "CAPSULE_RELEASED"
    ACCOUNT_NOTICE = "ACCOUNT_NOTICE"


class Channel(models.TextChoices):
    """Delivery channel of a notice."""

    IN_APP = "IN_APP"
    EMAIL = "EMAIL"


class NotificationStatus(models.TextChoices):
    """Delivery state; ACCEPTED means SMTP acceptance only."""

    AVAILABLE = "AVAILABLE"
    PENDING = "PENDING"
    IN_FLIGHT = "IN_FLIGHT"
    ACCEPTED = "ACCEPTED"
    FAILED = "FAILED"
    SUPPRESSED = "SUPPRESSED"


class Notification(models.Model):
    """One durable event-recipient-channel notice; EMAIL rows are the transactional outbox."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event_id = models.UUIDField()
    kind = models.CharField(max_length=20, choices=NotificationKind.choices)
    recipient_email = models.CharField(max_length=254)
    channel = models.CharField(max_length=8, choices=Channel.choices)
    capsule_id = models.UUIDField(null=True)
    activation_id = models.UUIDField(null=True)
    status = models.CharField(max_length=10, choices=NotificationStatus.choices)
    payload = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True)
    retry_cycle = models.PositiveIntegerField(default=1)
    cycle_started_at = models.DateTimeField(null=True)
    next_attempt_at = models.DateTimeField(null=True)
    lease_until = models.DateTimeField(null=True)
    claim_token = models.UUIDField(null=True)
    completed_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["event_id", "recipient_email", "channel"], name="one_notice_per_event_recipient_channel"
            )
        ]
        indexes = [models.Index(fields=["status", "next_attempt_at"])]


class EmailAttempt(models.Model):
    """One reserved transport attempt; an ambiguous attempt still consumes budget."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    notification = models.ForeignKey(Notification, on_delete=models.CASCADE, related_name="attempts")
    retry_cycle = models.PositiveIntegerField()
    attempt_number = models.PositiveSmallIntegerField()
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True)
    outcome = models.CharField(max_length=12, null=True)
    error_code = models.CharField(max_length=40, null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["notification", "retry_cycle", "attempt_number"], name="one_attempt_number_per_cycle"
            )
        ]
