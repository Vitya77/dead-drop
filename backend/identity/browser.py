import hmac

from django.conf import settings
from django.http import HttpRequest
from rest_framework.response import Response

from core.errors import ApiError
from identity.constants import CSRF_COOKIE, CSRF_HEADER, REFRESH_COOKIE, REFRESH_COOKIE_PATH, SESSION_MAX_AGE
from identity.tokens import generate_secret


def client_ip(request: HttpRequest) -> str:
    """Return the address of the calling client.

    :param request: The incoming request.
    :returns: The remote address; behind the trusted reverse proxy, the address it appended to ``X-Forwarded-For``.
    """
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if settings.TRUST_PROXY and forwarded:
        return forwarded.split(",")[-1].strip()

    return request.META.get("REMOTE_ADDR", "unknown")


def check_origin(request: HttpRequest) -> None:
    """Reject browser requests that come from a foreign origin.

    :param request: The incoming request.
    :raises ApiError: ``CSRF_FAILED`` when an ``Origin`` header is present and not allowed.
    """
    origin = request.headers.get("Origin")
    if origin is not None and origin not in settings.ALLOWED_ORIGINS:
        raise ApiError("CSRF_FAILED", "Origin is not allowed.")


def check_csrf(request: HttpRequest) -> None:
    """Validate the double-submit CSRF token and the origin of a cookie-authenticated request.

    :param request: The incoming request.
    :raises ApiError: ``CSRF_FAILED`` when the header is missing or differs from the cookie.
    """
    check_origin(request)
    header = request.headers.get(CSRF_HEADER, "")
    cookie = request.COOKIES.get(CSRF_COOKIE, "")
    if not header or not hmac.compare_digest(header, cookie):
        raise ApiError("CSRF_FAILED", "Missing or invalid CSRF token.")


def set_session_cookies(response: Response, refresh_token: str) -> None:
    """Attach the refresh cookie and a fresh CSRF cookie to a response.

    :param response: The response being built.
    :param refresh_token: The raw refresh token.
    """
    max_age = int(SESSION_MAX_AGE.total_seconds())
    response.set_cookie(
        REFRESH_COOKIE,
        refresh_token,
        max_age=max_age,
        path=REFRESH_COOKIE_PATH,
        secure=settings.COOKIE_SECURE,
        httponly=True,
        samesite="Strict",
    )
    response.set_cookie(
        CSRF_COOKIE, generate_secret(), max_age=max_age, path="/", secure=settings.COOKIE_SECURE, samesite="Strict"
    )


def clear_session_cookies(response: Response) -> None:
    """Remove the refresh and CSRF cookies.

    :param response: The response being built.
    """
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)
    response.delete_cookie(CSRF_COOKIE, path="/")
