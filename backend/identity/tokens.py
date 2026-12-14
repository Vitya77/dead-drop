import hashlib
import secrets
import uuid
from datetime import datetime
from typing import Any

import jwt
from django.conf import settings
from django.utils import timezone

from identity.constants import ACCESS_TOKEN_TTL

JWT_ALGORITHM = "HS256"


def generate_secret() -> str:
    """Create an unguessable opaque token.

    :returns: A URL-safe random string.
    """
    return secrets.token_urlsafe(48)


def hash_secret(raw: str) -> str:
    """Hash an opaque token for storage.

    :param raw: The raw token.
    :returns: Hex SHA-256 digest.
    """
    return hashlib.sha256(raw.encode()).hexdigest()


def encode_access_token(account_id: uuid.UUID, session_id: uuid.UUID, now: datetime | None = None) -> str:
    """Sign a short-lived access token bound to a session.

    :param account_id: The authenticated account.
    :param session_id: The session whose revocation also revokes this token.
    :param now: Issue time; defaults to the current time.
    :returns: The encoded JWT.
    """
    issued_at = now or timezone.now()
    claims = {
        "sub": str(account_id),
        "sid": str(session_id),
        "iat": issued_at,
        "exp": issued_at + ACCESS_TOKEN_TTL,
    }

    return jwt.encode(claims, settings.SECRET_KEY, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    """Verify signature and expiry of an access token.

    :param token: The encoded JWT.
    :returns: The verified claims.
    :raises jwt.PyJWTError: if the token is malformed, tampered with or expired.
    """
    return jwt.decode(token, settings.SECRET_KEY, algorithms=[JWT_ALGORITHM], options={"require": ["exp", "sid", "sub"]})
