from typing import Any

from capsules.models import AssignmentStatus, Capsule, ConditionType, GrantStatus
from capsules.engine import condition_status, inactivity_timeline
from capsules.serializers_support import CONDITION_ORDER
from core.timeutils import iso


def summary(capsule: Capsule) -> dict[str, Any]:
    """Describe a capsule without its content.

    :param capsule: The capsule.
    :returns: The ``CapsuleSummary`` payload.
    """
    return {"id": str(capsule.id), "title": capsule.title, "state": capsule.state, "updatedAt": iso(capsule.updated_at)}


def _policy(capsule: Capsule) -> dict[str, Any]:
    """Describe the capsule's stored release policy.

    :param capsule: The capsule.
    :returns: The ``ReleasePolicy`` payload with ``None`` for unset values.
    """
    conditions = {c.type: c for c in capsule.conditions.all()}
    date = conditions.get(ConditionType.DATE)
    inactivity = conditions.get(ConditionType.INACTIVITY)

    return {
        "operator": capsule.policy_operator,
        "conditions": [kind for kind in CONDITION_ORDER if kind in conditions],
        "releaseAt": iso(date.release_at) if date else None,
        "inactivityDays": inactivity.inactivity_days if inactivity else None,
    }


def detail(capsule: Capsule) -> dict[str, Any]:
    """Describe a capsule for its owner.

    :param capsule: The capsule.
    :returns: The ``Capsule`` payload including message, participants and policy.
    """
    activation = capsule.activations.filter(invalidated_at__isnull=True).first()
    release = getattr(capsule, "release_event", None)

    return {
        **summary(capsule),
        "message": capsule.message,
        "recipients": list(
            capsule.recipients.filter(status=GrantStatus.INVITED).order_by("created_at").values_list("canonical_email", flat=True)
        ),
        "approvers": list(
            capsule.approvers.filter(status=AssignmentStatus.DESIGNATED).order_by("id").values_list("canonical_email", flat=True)
        ),
        "policy": _policy(capsule),
        "version": capsule.version,
        "activationId": str(activation.id) if activation else None,
        "activatedAt": iso(activation.activated_at) if activation else None,
        "releasedAt": iso(release.released_at) if release else None,
        "conditionStatus": condition_status(capsule),
        "inactivity": _timeline(capsule),
    }


def _timeline(capsule: Capsule) -> dict[str, str | None] | None:
    """Describe inactivity deadlines with ISO timestamps.

    :param capsule: The capsule.
    :returns: Baseline, expiry, warning and grace instants, or ``None`` when not applicable.
    """
    timeline = inactivity_timeline(capsule)

    return {key: iso(value) for key, value in timeline.items()} if timeline else None
