import hashlib

from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core import ratelimit
from core.emails import canonicalize_email
from core.errors import ApiError
from identity import deletion, services
from identity.browser import check_csrf, check_origin, clear_session_cookies, client_ip, set_session_cookies
from identity.constants import (
    ACCESS_TOKEN_TTL,
    LOGIN_FAILURE_LIMIT,
    LOGIN_IP_FAILURE_LIMIT,
    LOGIN_WINDOW_SECONDS,
    PUBLIC_ENDPOINT_LIMIT,
    PUBLIC_ENDPOINT_WINDOW_SECONDS,
    REFRESH_COOKIE,
)
from identity.models import Account
from identity.permissions import current_account, verified_account
from identity.serializers import (
    EmailSerializer,
    LoginSerializer,
    RegisterSerializer,
    ResetConfirmSerializer,
    TokenSerializer,
    PasswordSerializer,
)


class PublicView(APIView):
    """Base for unauthenticated endpoints with a per-client rate limit."""

    authentication_classes: list = []
    scope: str = "public"

    def throttle(self, request: Request) -> None:
        """Count the request against the endpoint's per-IP limit.

        :param request: The incoming request.
        :raises ApiError: ``RATE_LIMITED`` when the limit is exceeded.
        """
        ratelimit.hit(self.scope, client_ip(request), PUBLIC_ENDPOINT_LIMIT, PUBLIC_ENDPOINT_WINDOW_SECONDS)


def token_response(access_token: str) -> dict[str, object]:
    """Build the token response body.

    :param access_token: The encoded access token.
    :returns: The ``TokenResponse`` payload.
    """
    return {"accessToken": access_token, "tokenType": "Bearer", "expiresIn": int(ACCESS_TOKEN_TTL.total_seconds())}


class RegisterView(PublicView):
    """Register an account."""

    scope = "register"

    def post(self, request: Request) -> Response:
        """Create an unverified account and queue verification.

        :param request: The incoming request.
        :returns: 202 regardless of whether the email was already registered.
        """
        self.throttle(request)
        data = RegisterSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.register(data.validated_data["email"], data.validated_data["password"], data.validated_data["displayName"])

        return Response(status=202)


class ResendVerificationView(PublicView):
    """Request a replacement verification link."""

    scope = "resend-verification"

    def post(self, request: Request) -> Response:
        """Queue a new verification email for an unverified account.

        :param request: The incoming request.
        :returns: 202 regardless of whether the account exists.
        """
        self.throttle(request)
        data = EmailSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        ratelimit.hit(
            "resend-email",
            canonicalize_email(data.validated_data["email"]),
            PUBLIC_ENDPOINT_LIMIT // 2,
            PUBLIC_ENDPOINT_WINDOW_SECONDS,
        )
        services.resend_verification(data.validated_data["email"])

        return Response(status=202)


class VerifyEmailView(PublicView):
    """Confirm email ownership."""

    scope = "verify-email"

    def post(self, request: Request) -> Response:
        """Verify the account behind a single-use token.

        :param request: The incoming request.
        :returns: 204 on success.
        """
        self.throttle(request)
        data = TokenSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.verify_email(data.validated_data["token"])

        return Response(status=204)


class LoginView(PublicView):
    """Authenticate and start a session."""

    def post(self, request: Request) -> Response:
        """Check credentials, throttle failures and set the session cookies.

        :param request: The incoming request.
        :returns: The access token; the refresh token travels in an HttpOnly cookie.
        """
        check_origin(request)
        data = LoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        email = canonicalize_email(data.validated_data["email"])
        pair = hashlib.sha256(f"{email}|{client_ip(request)}".encode()).hexdigest()
        self._ensure_not_throttled(pair, client_ip(request))

        account = self._authenticate(email, data.validated_data["password"], pair, client_ip(request))
        access, refresh = services.start_session(account)
        ratelimit.reset("login-pair", pair)
        response = Response(token_response(access))
        set_session_cookies(response, refresh)

        return response

    def _ensure_not_throttled(self, pair: str, ip: str) -> None:
        """Reject the attempt when failure limits are already reached.

        :param pair: Hash identifying the account and client pair.
        :param ip: The client address.
        :raises ApiError: ``RATE_LIMITED`` when a limit is reached.
        """
        too_many_pair = ratelimit.failures("login-pair", pair) >= LOGIN_FAILURE_LIMIT
        too_many_ip = ratelimit.failures("login-ip", ip) >= LOGIN_IP_FAILURE_LIMIT
        if too_many_pair or too_many_ip:
            raise ApiError("RATE_LIMITED", headers={"Retry-After": str(LOGIN_WINDOW_SECONDS)})

    def _authenticate(self, email: str, password: str, pair: str, ip: str) -> Account:
        """Verify credentials and count a failure when they are wrong.

        :param email: Canonical email.
        :param password: Plaintext password.
        :param pair: Hash identifying the account and client pair.
        :param ip: The client address.
        :returns: The authenticated account.
        :raises ApiError: ``INVALID_CREDENTIALS`` or ``ACCOUNT_SUSPENDED``.
        """
        try:
            return services.authenticate(email, password)
        except ApiError as error:
            if error.code == "INVALID_CREDENTIALS":
                ratelimit.record_failure("login-pair", pair, LOGIN_WINDOW_SECONDS)
                ratelimit.record_failure("login-ip", ip, LOGIN_WINDOW_SECONDS)
            raise


class RefreshView(APIView):
    """Rotate the refresh token."""

    authentication_classes: list = []

    def post(self, request: Request) -> Response:
        """Rotate the cookie token and issue a new access token.

        :param request: The incoming request.
        :returns: The new access token and a rotated refresh cookie.
        :raises ApiError: ``AUTHENTICATION_REQUIRED`` without a cookie, or the rotation failure.
        """
        check_csrf(request)
        raw = request.COOKIES.get(REFRESH_COOKIE)
        if not raw:
            raise ApiError("AUTHENTICATION_REQUIRED")

        access, new_refresh = services.refresh(raw)
        response = Response(token_response(access))
        set_session_cookies(response, new_refresh)

        return response


class LogoutView(APIView):
    """Revoke the current session."""

    authentication_classes: list = []

    def post(self, request: Request) -> Response:
        """Revoke the session behind the refresh cookie and clear cookies.

        :param request: The incoming request.
        :returns: 204; repeating the call is safe.
        """
        check_csrf(request)
        raw = request.COOKIES.get(REFRESH_COOKIE)
        if raw:
            services.logout(raw)
        response = Response(status=204)
        clear_session_cookies(response)

        return response


class PasswordResetView(PublicView):
    """Request a recovery email."""

    scope = "password-reset"

    def post(self, request: Request) -> Response:
        """Queue a recovery email when the account exists.

        :param request: The incoming request.
        :returns: 202 regardless of whether the account exists.
        """
        self.throttle(request)
        data = EmailSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        ratelimit.hit(
            "password-reset-email",
            canonicalize_email(data.validated_data["email"]),
            PUBLIC_ENDPOINT_LIMIT // 2,
            PUBLIC_ENDPOINT_WINDOW_SECONDS,
        )
        services.request_password_reset(data.validated_data["email"])

        return Response(status=202)


class PasswordResetConfirmView(PublicView):
    """Set a new password through a recovery link."""

    scope = "password-reset-confirm"

    def post(self, request: Request) -> Response:
        """Change the password and revoke all sessions.

        :param request: The incoming request.
        :returns: 204 on success.
        """
        self.throttle(request)
        data = ResetConfirmSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.reset_password(data.validated_data["token"], data.validated_data["password"])

        return Response(status=204)


class MeView(APIView):
    """The authenticated account's profile."""

    def get(self, request: Request) -> Response:
        """Describe the caller.

        :param request: The incoming request.
        :returns: Basic account fields; no credentials.
        """
        account = current_account(request)

        return Response(
            {
                "id": str(account.id),
                "email": account.canonical_email,
                "displayName": account.display_name,
                "status": account.status,
                "isAdmin": account.is_admin,
                "lastCheckInAt": account.last_check_in_at,
            }
        )

    def delete(self, request: Request) -> Response:
        """Delete the caller's account after re-entering the password.

        :param request: The incoming request.
        :returns: 204; all sessions are revoked.
        """
        account = verified_account(request)
        ratelimit.hit("delete-account", str(account.id), PUBLIC_ENDPOINT_LIMIT // 2, PUBLIC_ENDPOINT_WINDOW_SECONDS)
        body = PasswordSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        deletion.delete_account(account, body.validated_data["password"])

        return Response(status=204)
