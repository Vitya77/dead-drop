import uuid

from django.db import models
from django.db.models import Q

from identity.models import Account


class CapsuleState(models.TextChoices):
    """Lifecycle state of a capsule; DELETED is internal and never exposed."""

    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    RELEASED = "RELEASED"
    DELETED = "DELETED"


class ConditionType(models.TextChoices):
    """Kind of release predicate."""

    DATE = "DATE"
    APPROVAL = "APPROVAL"
    INACTIVITY = "INACTIVITY"


class Operator(models.TextChoices):
    """How selected predicates combine."""

    ALL = "ALL"
    ANY = "ANY"


class Capsule(models.Model):
    """The current editable message and its lifecycle."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(Account, on_delete=models.CASCADE, related_name="capsules")
    title = models.CharField(max_length=120, blank=True, default="")
    message = models.TextField(blank=True, default="")
    state = models.CharField(max_length=10, choices=CapsuleState.choices, default=CapsuleState.DRAFT)
    version = models.PositiveIntegerField(default=1)
    policy_operator = models.CharField(max_length=3, choices=Operator.choices, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True)
    purge_due_at = models.DateTimeField(null=True)

    class Meta:
        indexes = [models.Index(fields=["owner", "state"])]


class ReleaseCondition(models.Model):
    """One selected release predicate with its parameter."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    capsule = models.ForeignKey(Capsule, on_delete=models.CASCADE, related_name="conditions")
    type = models.CharField(max_length=10, choices=ConditionType.choices)
    release_at = models.DateTimeField(null=True)
    inactivity_days = models.PositiveSmallIntegerField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["capsule", "type"], name="one_condition_per_type")]


class Activation(models.Model):
    """One confirmed evaluation run of a capsule."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    capsule = models.ForeignKey(Capsule, on_delete=models.CASCADE, related_name="activations")
    activated_at = models.DateTimeField()
    invalidated_at = models.DateTimeField(null=True)
    warning_started_at = models.DateTimeField(null=True)
    warning_event_id = models.UUIDField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["capsule"], condition=Q(invalidated_at__isnull=True), name="one_live_activation_per_capsule"
            )
        ]


class GrantStatus(models.TextChoices):
    """State of a recipient grant."""

    INVITED = "INVITED"
    DISMISSED = "DISMISSED"
    REMOVED = "REMOVED"


class RecipientGrant(models.Model):
    """Intended audience member, possibly not yet registered."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    capsule = models.ForeignKey(Capsule, on_delete=models.CASCADE, related_name="recipients")
    canonical_email = models.CharField(max_length=254, null=True)
    status = models.CharField(max_length=10, choices=GrantStatus.choices, default=GrantStatus.INVITED)
    created_at = models.DateTimeField(auto_now_add=True)
    removed_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["capsule", "canonical_email"], name="one_grant_per_email")]


class AssignmentStatus(models.TextChoices):
    """State of an approver assignment."""

    DESIGNATED = "DESIGNATED"
    REMOVED = "REMOVED"


class ApproverAssignment(models.Model):
    """Configured approver, possibly not yet registered."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    capsule = models.ForeignKey(Capsule, on_delete=models.CASCADE, related_name="approvers")
    canonical_email = models.CharField(max_length=254, null=True)
    status = models.CharField(max_length=10, choices=AssignmentStatus.choices, default=AssignmentStatus.DESIGNATED)
    removed_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["capsule", "canonical_email"], name="one_assignment_per_email")]


class Approval(models.Model):
    """A verified approver's immutable confirmation for one activation."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    activation = models.ForeignKey(Activation, on_delete=models.CASCADE, related_name="approvals")
    assignment = models.ForeignKey(ApproverAssignment, on_delete=models.CASCADE, related_name="approvals")
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name="approvals")
    approved_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["activation", "assignment"], name="one_approval_per_assignment"),
            models.UniqueConstraint(fields=["activation", "account"], name="one_approval_per_account"),
        ]


class ReleaseEvent(models.Model):
    """Stable evidence of the single release of a capsule."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    capsule = models.OneToOneField(Capsule, on_delete=models.CASCADE, related_name="release_event")
    activation = models.OneToOneField(Activation, on_delete=models.CASCADE, related_name="release_event")
    released_at = models.DateTimeField()


class IdempotencyRecord(models.Model):
    """Bounded replay of a create or activate request."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name="idempotency_records")
    key = models.CharField(max_length=64)
    operation = models.CharField(max_length=32)
    resource_ref = models.UUIDField(null=True)
    request_hash = models.CharField(max_length=64)
    response_status = models.PositiveSmallIntegerField()
    response_snapshot = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["account", "key"], name="one_record_per_key")]
