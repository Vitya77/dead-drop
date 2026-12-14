from datetime import datetime

from django.utils import timezone

from capsules.constants import (
    MAX_HORIZON_YEARS,
    MAX_INACTIVITY_DAYS,
    MAX_MESSAGE_LENGTH,
    MAX_PARTICIPANTS,
    MIN_INACTIVITY_DAYS,
)
from capsules.models import AssignmentStatus, Capsule, ConditionType, GrantStatus
from core.errors import ApiError


def add_years(moment: datetime, years: int) -> datetime:
    """Add calendar years, clamping an invalid leap-day anniversary to the month's last day.

    :param moment: The starting instant.
    :param years: Number of calendar years to add.
    :returns: The shifted instant with the same time of day.
    """
    try:
        return moment.replace(year=moment.year + years)
    except ValueError:
        return moment.replace(year=moment.year + years, day=28)


def validate_message_length(message: str) -> None:
    """Reject messages over the code-point limit.

    :param message: The message text.
    :raises ApiError: ``MESSAGE_TOO_LONG`` when it exceeds 20,000 code points.
    """
    if len(message) > MAX_MESSAGE_LENGTH:
        raise ApiError("MESSAGE_TOO_LONG", f"Message must not exceed {MAX_MESSAGE_LENGTH} characters.")


def _validate_release_date(release_at: datetime | None) -> None:
    """Check that a date condition is set, in the future and within five calendar years.

    :param release_at: The configured release instant.
    :raises ApiError: ``POLICY_INCOMPLETE`` when missing, ``RELEASE_DATE_IN_PAST`` when out of range.
    """
    if release_at is None:
        raise ApiError("POLICY_INCOMPLETE", "A date condition needs releaseAt.")

    now = timezone.now()
    if release_at <= now or release_at > add_years(now, MAX_HORIZON_YEARS):
        raise ApiError("RELEASE_DATE_IN_PAST", "releaseAt must be in the future and within five years.")


def _validate_inactivity(days: int | None) -> None:
    """Check the inactivity interval.

    :param days: The configured interval in days.
    :raises ApiError: ``POLICY_INCOMPLETE`` when missing or outside 1-365.
    """
    if days is None or not MIN_INACTIVITY_DAYS <= days <= MAX_INACTIVITY_DAYS:
        raise ApiError("POLICY_INCOMPLETE", "An inactivity condition needs inactivityDays from 1 to 365.")


def validate_for_activation(capsule: Capsule) -> None:
    """Run every activation rule against the capsule's saved content, policy and participants.

    :param capsule: The capsule to activate.
    :raises ApiError: with the matching code when any rule fails.
    """
    message = capsule.message
    if not message.strip():
        raise ApiError("POLICY_INCOMPLETE", "The message must not be empty.")
    validate_message_length(message)

    recipients = capsule.recipients.filter(status=GrantStatus.INVITED).count()
    if not 1 <= recipients <= MAX_PARTICIPANTS:
        raise ApiError("POLICY_INCOMPLETE", "Between 1 and 10 recipients are required.")

    conditions = {c.type: c for c in capsule.conditions.all()}
    if not conditions:
        raise ApiError("POLICY_INCOMPLETE", "At least one release condition is required.")
    if len(conditions) > 1 and capsule.policy_operator is None:
        raise ApiError("POLICY_INCOMPLETE", "An ALL or ANY operator is required.")

    if ConditionType.DATE in conditions:
        _validate_release_date(conditions[ConditionType.DATE].release_at)
    if ConditionType.INACTIVITY in conditions:
        _validate_inactivity(conditions[ConditionType.INACTIVITY].inactivity_days)
    if ConditionType.APPROVAL in conditions:
        approvers = capsule.approvers.filter(status=AssignmentStatus.DESIGNATED).count()
        if not 1 <= approvers <= MAX_PARTICIPANTS:
            raise ApiError("POLICY_INCOMPLETE", "Between 1 and 10 approvers are required.")
