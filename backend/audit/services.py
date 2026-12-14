import uuid

from django.utils import timezone

from audit.models import AuditEvent, Heartbeat, RecoveryKind, RecoveryRecord
from core.context import current_trace_id


def record_audit(
    event_type: str,
    actor: uuid.UUID | None = None,
    obj: uuid.UUID | None = None,
    outcome: str = "SUCCESS",
) -> None:
    """Write a metadata-only audit event correlated with the current request or task.

    :param event_type: Name of the transition, for example ``ACTIVATION``.
    :param actor: Opaque id of the acting account.
    :param obj: Opaque id of the affected object.
    :param outcome: Result of the operation.
    """
    AuditEvent.objects.create(
        event_type=event_type, actor_ref=actor, object_ref=obj, correlation_id=current_trace_id(), outcome=outcome
    )


def record_recovery(
    kind: str,
    account: uuid.UUID | None = None,
    capsule: uuid.UUID | None = None,
    participant: uuid.UUID | None = None,
    activation: uuid.UUID | None = None,
    event: uuid.UUID | None = None,
) -> None:
    """Write protected recovery evidence with opaque references only.

    :param kind: A ``RecoveryKind`` value.
    :param account: Affected account reference.
    :param capsule: Affected capsule reference.
    :param participant: Affected grant or assignment reference.
    :param activation: Activation reference for release evidence.
    :param event: Release event reference.
    """
    RecoveryRecord.objects.create(
        kind=kind,
        account_ref=account,
        capsule_ref=capsule,
        participant_ref=participant,
        activation_ref=activation,
        event_ref=event,
    )


__all__ = ["RecoveryKind", "record_audit", "record_recovery"]


def touch_heartbeat(name: str) -> None:
    """Record that a background duty just completed a pass.

    :param name: Duty name such as ``evaluation``, ``outbox`` or ``backup``.
    """
    Heartbeat.objects.update_or_create(name=name, defaults={"at": timezone.now()})
