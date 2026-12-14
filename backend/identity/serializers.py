from typing import Any

from rest_framework import serializers

from core.errors import ApiError
from identity.constants import PASSWORD_MAX_LENGTH


class StrictSerializer(serializers.Serializer):
    """Serializer that rejects unknown fields instead of ignoring them."""

    def to_internal_value(self, data: Any) -> dict[str, Any]:
        """Validate input and reject keys that are not declared fields.

        :param data: The parsed request body.
        :returns: The validated values.
        :raises ApiError: ``MALFORMED_REQUEST`` when the body is not an object or has unknown fields.
        """
        if not isinstance(data, dict):
            raise ApiError("MALFORMED_REQUEST", "Body must be a JSON object.")
        unknown = set(data) - set(self.fields)
        if unknown:
            raise ApiError("MALFORMED_REQUEST", f"Unknown fields: {', '.join(sorted(unknown))}.")

        return super().to_internal_value(data)


class RegisterSerializer(StrictSerializer):
    """Body of the registration request."""

    email = serializers.CharField(max_length=254)
    password = serializers.CharField(max_length=PASSWORD_MAX_LENGTH, trim_whitespace=False)
    displayName = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")


class LoginSerializer(StrictSerializer):
    """Body of the login request."""

    email = serializers.CharField(max_length=254)
    password = serializers.CharField(max_length=PASSWORD_MAX_LENGTH, trim_whitespace=False)


class EmailSerializer(StrictSerializer):
    """Body of requests identified only by an email address."""

    email = serializers.CharField(max_length=254)


class TokenSerializer(StrictSerializer):
    """Body carrying a one-time token."""

    token = serializers.CharField(min_length=32, max_length=256)


class ResetConfirmSerializer(TokenSerializer):
    """Body of the password-reset confirmation."""

    password = serializers.CharField(max_length=PASSWORD_MAX_LENGTH, trim_whitespace=False)


class PasswordSerializer(StrictSerializer):
    """Body carrying the current password for sensitive actions."""

    password = serializers.CharField(max_length=PASSWORD_MAX_LENGTH, trim_whitespace=False)
