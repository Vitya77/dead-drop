import uuid

from django.db import models


class AuditEvent(models.Model):
    """Metadata-only explanation of a state transition; never holds message text or secrets."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event_type = models.CharField(max_length=32)
    occurred_at = models.DateTimeField(auto_now_add=True)
    actor_ref = models.UUIDField(null=True)
    object_ref = models.UUIDField(null=True)
    correlation_id = models.CharField(max_length=64)
    outcome = models.CharField(max_length=16, default="SUCCESS")

    class Meta:
        indexes = [models.Index(fields=["object_ref", "occurred_at"]), models.Index(fields=["occurred_at"])]


class RecoveryKind(models.TextChoices):
    """What protected recovery evidence records."""

    ACCOUNT_DELETED = "ACCOUNT_DELETED"
    CAPSULE_DELETED = "CAPSULE_DELETED"
    ACCESS_REMOVED = "ACCESS_REMOVED"
    RELEASE_COMMITTED = "RELEASE_COMMITTED"


class RecoveryRecord(models.Model):
    """Opaque evidence that lets a restored snapshot be reconciled; holds no content or identity."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=20, choices=RecoveryKind.choices)
    account_ref = models.UUIDField(null=True)
    capsule_ref = models.UUIDField(null=True)
    participant_ref = models.UUIDField(null=True)
    activation_ref = models.UUIDField(null=True)
    event_ref = models.UUIDField(null=True)
    occurred_at = models.DateTimeField(auto_now_add=True)


class Heartbeat(models.Model):
    """Last successful run of a background duty, used for operational health."""

    name = models.CharField(max_length=32, primary_key=True)
    at = models.DateTimeField()
