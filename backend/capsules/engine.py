import logging
import uuid
from datetime import datetime, timedelta
from typing import Any

from django.db import transaction
from django.db.models import DateTimeField, ExpressionWrapper, F, Q
from django.db.models.functions import Greatest
from django.utils import timezone

from capsules.constants import INACTIVITY_GRACE
from capsules.models import (
    Activation,
    AssignmentStatus,
    Capsule,
    CapsuleState,
    ConditionType,
    GrantStatus,
    Operator,
    ReleaseCondition,
    ReleaseEvent,
)
from audit.services import RecoveryKind, record_audit, record_recovery
from identity.models import Account, AccountStatus
from notifications.models import NotificationKind
from notifications.services import create_notice, suppress_capsule_notices

logger = logging.getLogger(__name__)

BATCH_SIZE = 50
MAX_LOCK_RETRIES = 3


def live_activation(capsule: Capsule) -> Activation | None:
    """Return the capsule's non-invalidated activation.

    :param capsule: The capsule.
    :returns: The live activation, or ``None`` for drafts and paused capsules.
    """
    return capsule.activations.filter(invalidated_at__isnull=True).first()


def inactivity_baseline(capsule: Capsule, activation: Activation) -> datetime:
    """Compute the later of activation time and the owner's latest check-in.

    :param capsule: The capsule, with its owner loaded.
    :param activation: The live activation.
    :returns: The instant the inactivity interval counts from.
    """
    check_in = capsule.owner.last_check_in_at
    return max(activation.activated_at, check_in) if check_in else activation.activated_at


def _date_satisfied(condition: ReleaseCondition, now: datetime) -> bool:
    """Evaluate a date condition against server time.

    :param condition: The DATE condition.
    :param now: Server time.
    :returns: Whether the stored instant has been reached.
    """
    return condition.release_at is not None and now >= condition.release_at


def approvals_satisfied(capsule: Capsule, activation: Activation) -> bool:
    """Check that every designated approver currently has a valid approval.

    A removed designation keeps the predicate unsatisfied until the owner replaces it.

    :param capsule: The capsule.
    :param activation: The live activation.
    :returns: Whether all designated approvers approved and are still active accounts.
    """
    assignments = list(capsule.approvers.all())
    if not assignments or any(a.status != AssignmentStatus.DESIGNATED for a in assignments):
        return False

    approved_emails = set(
        activation.approvals.filter(account__status=AccountStatus.ACTIVE).values_list("account__canonical_email", flat=True)
    )

    return all(a.canonical_email in approved_emails for a in assignments)


def _inactivity_satisfied(activation: Activation, now: datetime) -> bool:
    """Check that the seven-day grace after the warning has passed.

    :param activation: The live activation.
    :param now: Server time.
    :returns: Whether inactivity is satisfied.
    """
    if activation.warning_started_at is None:
        return False

    return now >= activation.warning_started_at + INACTIVITY_GRACE


def condition_status(capsule: Capsule, now: datetime | None = None) -> dict[str, bool]:
    """Evaluate every selected predicate of a capsule.

    :param capsule: The capsule, with its owner loaded.
    :param now: Server time; defaults to the current time.
    :returns: Satisfied flag per selected condition type.
    """
    now = now or timezone.now()
    activation = live_activation(capsule)
    result: dict[str, bool] = {}
    for condition in capsule.conditions.all():
        if condition.type == ConditionType.DATE:
            result[condition.type] = _date_satisfied(condition, now)
        elif activation is None:
            result[condition.type] = False
        elif condition.type == ConditionType.APPROVAL:
            result[condition.type] = approvals_satisfied(capsule, activation)
        else:
            result[condition.type] = _inactivity_satisfied(activation, now)

    return result


def expression_true(operator: str | None, statuses: dict[str, bool]) -> bool:
    """Combine predicate results with the capsule's flat operator.

    :param operator: ``ALL`` or ``ANY``; a single condition ignores it.
    :param statuses: Satisfied flag per selected condition type.
    :returns: Whether the release expression holds.
    """
    if not statuses:
        return False
    if operator == Operator.ANY:
        return any(statuses.values())

    return all(statuses.values())


def inactivity_timeline(capsule: Capsule) -> dict[str, Any] | None:
    """Describe the inactivity baseline and deadlines for an active capsule.

    :param capsule: The capsule, with its owner loaded.
    :returns: Baseline, expiry, warning and grace instants, or ``None`` when not applicable.
    """
    condition = capsule.conditions.filter(type=ConditionType.INACTIVITY).first()
    activation = live_activation(capsule)
    if condition is None or activation is None or condition.inactivity_days is None:
        return None

    baseline = inactivity_baseline(capsule, activation)
    warning = activation.warning_started_at

    return {
        "baselineAt": baseline,
        "expiresAt": baseline + timedelta(days=condition.inactivity_days),
        "warningStartedAt": warning,
        "graceEndsAt": warning + INACTIVITY_GRACE if warning else None,
    }


def _lock_accounts(account_ids: set[uuid.UUID]) -> None:
    """Lock account rows in UUID order.

    :param account_ids: The accounts to lock.
    """
    ordered = sorted(account_ids, key=str)
    list(Account.objects.select_for_update().filter(pk__in=ordered).order_by("pk"))


def _lock_set(capsule: Capsule) -> set[uuid.UUID]:
    """Discover the accounts that must be locked before this capsule: owner and approvers.

    :param capsule: The capsule as last read.
    :returns: Account ids to lock.
    """
    ids = {capsule.owner_id}
    emails = capsule.approvers.values_list("canonical_email", flat=True)
    ids.update(Account.objects.filter(canonical_email__in=list(emails)).values_list("pk", flat=True))

    return ids


def _lock_for_evaluation(capsule_id: uuid.UUID) -> Capsule | None:
    """Lock owner and approver accounts in UUID order, then the capsule, revalidating the lock set.

    :param capsule_id: The capsule to evaluate.
    :returns: The locked capsule, or ``None`` when it no longer exists.
    """
    for _ in range(MAX_LOCK_RETRIES):
        capsule = Capsule.objects.select_related("owner").filter(pk=capsule_id).first()
        if capsule is None:
            return None

        expected = _lock_set(capsule)
        _lock_accounts(expected)
        locked = Capsule.objects.select_for_update().select_related("owner").get(pk=capsule_id)
        if _lock_set(locked) == expected:
            return locked

    return None


def _start_warning(capsule: Capsule, activation: Activation, now: datetime) -> None:
    """Record the inactivity warning once per cycle and notify the owner.

    :param capsule: The locked capsule.
    :param activation: The live activation.
    :param now: Server time that starts the grace period.
    """
    activation.warning_started_at = now
    activation.warning_event_id = uuid.uuid4()
    activation.save(update_fields=["warning_started_at", "warning_event_id"])
    create_notice(
        activation.warning_event_id,
        NotificationKind.INACTIVITY_WARNING,
        capsule.owner.canonical_email,
        capsule.id,
        activation.id,
    )


def _warn_if_due(capsule: Capsule, activation: Activation, now: datetime) -> None:
    """Start the grace period when the inactivity interval has just elapsed.

    :param capsule: The locked capsule.
    :param activation: The live activation.
    :param now: Server time.
    """
    condition = capsule.conditions.filter(type=ConditionType.INACTIVITY).first()
    if condition is None or condition.inactivity_days is None or activation.warning_started_at is not None:
        return

    expires = inactivity_baseline(capsule, activation) + timedelta(days=condition.inactivity_days)
    if now >= expires:
        _start_warning(capsule, activation, now)


def _commit_release(capsule: Capsule, activation: Activation, now: datetime) -> ReleaseEvent:
    """Mark the capsule released and record the release event with its notices.

    :param capsule: The locked capsule.
    :param activation: The live activation.
    :param now: Server time recorded as the release instant.
    :returns: The release event.
    """
    event = ReleaseEvent.objects.create(capsule=capsule, activation=activation, released_at=now)
    capsule.state = CapsuleState.RELEASED
    capsule.version += 1
    capsule.save()
    suppress_capsule_notices(
        capsule.id, kinds=[NotificationKind.APPROVAL_REQUEST, NotificationKind.INACTIVITY_WARNING]
    )
    for grant in capsule.recipients.filter(status=GrantStatus.INVITED):
        create_notice(event.id, NotificationKind.CAPSULE_RELEASED, grant.canonical_email, capsule.id, activation.id)
    record_audit("RELEASE", None, capsule.id)
    record_recovery(RecoveryKind.RELEASE_COMMITTED, capsule=capsule.id, activation=activation.id, event=event.id)

    return event


def evaluate_capsule(capsule_id: uuid.UUID, now: datetime | None = None) -> bool:
    """Recheck one capsule under locks, start a due warning and release it at most once.

    :param capsule_id: The capsule to evaluate.
    :param now: Server time; defaults to the current time.
    :returns: Whether this call committed the release.
    """
    with transaction.atomic():
        capsule = _lock_for_evaluation(capsule_id)
        now = now or timezone.now()
        if capsule is None or capsule.state != CapsuleState.ACTIVE or capsule.owner.status != AccountStatus.ACTIVE:
            return False

        activation = live_activation(capsule)
        if activation is None:
            return False

        _warn_if_due(capsule, activation, now)
        statuses = condition_status(capsule, now)
        if not expression_true(capsule.policy_operator, statuses):
            return False

        _commit_release(capsule, activation, now)

    return True


def due_candidate_ids(now: datetime) -> list[uuid.UUID]:
    """Find active capsules that may be eligible for warning or release.

    :param now: Server time.
    :returns: Distinct capsule ids in stable order; each is rechecked under locks later.
    """
    live = Activation.objects.filter(invalidated_at__isnull=True, capsule__state=CapsuleState.ACTIVE)
    dates = live.filter(capsule__conditions__type=ConditionType.DATE, capsule__conditions__release_at__lte=now)
    approvals = live.filter(capsule__conditions__type=ConditionType.APPROVAL, approvals__isnull=False)
    baseline = Greatest(F("activated_at"), F("capsule__owner__last_check_in_at"))
    expiry = ExpressionWrapper(
        baseline + F("capsule__conditions__inactivity_days") * timedelta(days=1), output_field=DateTimeField()
    )
    inactivity = (
        live.filter(capsule__conditions__type=ConditionType.INACTIVITY)
        .annotate(expires=expiry)
        .filter(Q(expires__lte=now) | Q(warning_started_at__isnull=False))
    )

    ids: set[uuid.UUID] = set()
    for queryset in (dates, approvals, inactivity):
        ids.update(queryset.values_list("capsule_id", flat=True))

    return sorted(ids, key=str)


def evaluate_due_capsules(now: datetime | None = None) -> int:
    """Evaluate every due candidate in batches, each capsule in its own transaction.

    :param now: Server time; defaults to the current time.
    :returns: Number of capsules released by this pass.
    """
    now = now or timezone.now()
    released = 0
    candidates = due_candidate_ids(now)
    for start in range(0, len(candidates), BATCH_SIZE):
        for capsule_id in candidates[start : start + BATCH_SIZE]:
            try:
                released += evaluate_capsule(capsule_id)
            except Exception:
                logger.exception("Evaluation failed capsule=%s", capsule_id)

    return released
