import jwt
from django.utils import timezone
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.request import Request

from core.errors import ApiError
from identity.models import Account, AccountStatus, Session
from identity.tokens import decode_access_token


class AccessTokenAuthentication(BaseAuthentication):
    """Authenticate bearer access tokens and re-check session and account state on every request."""

    def authenticate(self, request: Request) -> tuple[Account, Session] | None:
        """Resolve the account behind a bearer token.

        :param request: The incoming request.
        :returns: ``(account, session)`` or ``None`` when no bearer token was sent.
        :raises ApiError: if the token is invalid or its session or account is no longer usable.
        """
        header = get_authorization_header(request).split()
        if len(header) != 2 or header[0].lower() != b"bearer":
            return None

        claims = self._decode(header[1].decode())
        session = Session.objects.select_related("account").filter(pk=claims["sid"]).first()
        if session is None or not self._is_usable(session):
            raise ApiError("SESSION_REVOKED")

        return session.account, session

    def _decode(self, token: str) -> dict[str, str]:
        """Verify a token and translate failures to an API error.

        :param token: The encoded JWT.
        :returns: The verified claims.
        :raises ApiError: ``AUTHENTICATION_REQUIRED`` for invalid or expired tokens.
        """
        try:
            return decode_access_token(token)
        except jwt.PyJWTError as exc:
            raise ApiError("AUTHENTICATION_REQUIRED") from exc

    def _is_usable(self, session: Session) -> bool:
        """Check revocation, absolute expiry and account state.

        :param session: The session named by the token.
        :returns: Whether the session may still authorize requests.
        """
        if session.revoked_at is not None or session.expires_at <= timezone.now():
            return False

        return session.account.status in (AccountStatus.UNVERIFIED, AccountStatus.ACTIVE)

    def authenticate_header(self, request: Request) -> str:
        """Return the challenge header so DRF answers 401 rather than 403.

        :param request: The incoming request.
        :returns: The ``WWW-Authenticate`` value.
        """
        return "Bearer"
