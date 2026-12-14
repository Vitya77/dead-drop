from datetime import datetime, timezone
from typing import Any

from django.utils.dateparse import parse_datetime
from rest_framework import serializers

from capsules.constants import MAX_INACTIVITY_DAYS, MAX_TITLE_LENGTH, MIN_INACTIVITY_DAYS
from capsules.models import ConditionType, Operator
from identity.serializers import StrictSerializer


class OffsetDateTimeField(serializers.Field):
    """ISO 8601 date-time that must carry an explicit UTC offset."""

    def to_internal_value(self, data: Any) -> datetime:
        """Parse a timestamp and normalize it to UTC.

        :param data: The raw JSON value.
        :returns: A timezone-aware UTC datetime.
        :raises serializers.ValidationError: when it is not a date-time with an explicit offset.
        """
        parsed = parse_datetime(data) if isinstance(data, str) else None
        if parsed is None or parsed.tzinfo is None:
            raise serializers.ValidationError("Provide an ISO 8601 date-time with an explicit offset.")

        return parsed.astimezone(timezone.utc)

    def to_representation(self, value: datetime) -> str:
        """Render a datetime as ISO 8601.

        :param value: The datetime.
        :returns: The ISO string.
        """
        return value.isoformat()


class PolicySerializer(StrictSerializer):
    """Release policy fields of a capsule write."""

    operator = serializers.ChoiceField(choices=Operator.values, allow_null=True)
    conditions = serializers.ListField(child=serializers.ChoiceField(choices=ConditionType.values), max_length=3)
    releaseAt = OffsetDateTimeField(allow_null=True)
    inactivityDays = serializers.IntegerField(
        min_value=MIN_INACTIVITY_DAYS, max_value=MAX_INACTIVITY_DAYS, allow_null=True
    )

    def validate_conditions(self, value: list[str]) -> list[str]:
        """Reject duplicate condition types.

        :param value: The requested condition types.
        :returns: The same list.
        :raises serializers.ValidationError: when a type repeats.
        """
        if len(set(value)) != len(value):
            raise serializers.ValidationError("Condition types must be unique.")

        return value

    def to_internal_value(self, data: Any) -> dict[str, Any]:
        """Reject non-integer inactivity intervals before DRF coerces them.

        :param data: The raw policy object.
        :returns: The validated policy fields.
        """
        value = data.get("inactivityDays") if isinstance(data, dict) else None
        if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
            raise serializers.ValidationError({"inactivityDays": ["A whole number of days is required."]})

        return super().to_internal_value(data)


class CapsuleWriteSerializer(StrictSerializer):
    """Body of create and edit requests; every field is optional."""

    title = serializers.CharField(max_length=MAX_TITLE_LENGTH, allow_blank=True)
    message = serializers.CharField(allow_blank=True, trim_whitespace=False, max_length=None)
    recipients = serializers.ListField(child=serializers.CharField(max_length=254))
    approvers = serializers.ListField(child=serializers.CharField(max_length=254))
    policy = PolicySerializer()
