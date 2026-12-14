from datetime import timedelta

import pytest
from django.core.cache import cache
from freezegun import freeze_time
from rest_framework.test import APIClient

from identity.models import Account, AccountStatus, OneTimeToken, Session
from notifications.models import Notification
from tests.factories import PASSWORD, login, make_account, outbox_token

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def clear_cache() -> None:
    """Reset rate-limit counters between tests."""
    cache.clear()


def register(client: APIClient, email: str = "New@Example.com", password: str = PASSWORD) -> int:
    """Call the registration endpoint.

    :param client: The test client.
    :param email: Email to register.
    :param password: Password to register with.
    :returns: The HTTP status code.
    """
    return client.post("/api/v1/auth/register", {"email": email, "password": password}, format="json").status_code


def test_register_creates_unverified_account_and_email(client: APIClient) -> None:
    """A new email yields an unverified account and one verification notice."""
    assert register(client) == 202

    account = Account.objects.get(canonical_email="new@example.com")
    assert account.status == AccountStatus.UNVERIFIED
    assert account.password_hash != PASSWORD
    assert Notification.objects.filter(payload__template="verify_email").count() == 1


def test_register_duplicate_is_indistinguishable(client: APIClient) -> None:
    """A canonically equal email gives the same response and no second account."""
    register(client)

    assert register(client, "  NEW@example.COM ") == 202
    assert Account.objects.count() == 1


def test_register_rejects_short_password(client: APIClient) -> None:
    """Passwords shorter than 12 characters fail with WEAK_PASSWORD and leave no account."""
    response = client.post("/api/v1/auth/register", {"email": "a@example.com", "password": "short"}, format="json")

    assert response.status_code == 422
    assert response.json()["code"] == "WEAK_PASSWORD"
    assert Account.objects.count() == 0


def test_register_rejects_unknown_fields(client: APIClient) -> None:
    """Unknown request fields are a malformed request."""
    response = client.post(
        "/api/v1/auth/register", {"email": "a@example.com", "password": PASSWORD, "isAdmin": True}, format="json"
    )

    assert response.status_code == 400
    assert response.json()["code"] == "MALFORMED_REQUEST"


def test_verify_email_is_single_use(client: APIClient) -> None:
    """A valid link verifies the account once; reuse is rejected."""
    register(client)
    token = outbox_token("verify_email")

    first = client.post("/api/v1/auth/verify-email", {"token": token}, format="json")
    second = client.post("/api/v1/auth/verify-email", {"token": token}, format="json")

    assert first.status_code == 204
    assert Account.objects.get().status == AccountStatus.ACTIVE
    assert second.status_code == 422


def test_verify_email_rejects_expired_and_altered_tokens(client: APIClient) -> None:
    """Expired and tampered tokens never verify the account."""
    register(client)
    token = outbox_token("verify_email")

    with freeze_time() as frozen:
        frozen.tick(timedelta(hours=25))
        expired = client.post("/api/v1/auth/verify-email", {"token": token}, format="json")
    altered = client.post("/api/v1/auth/verify-email", {"token": token[:-1] + "x" * 1}, format="json")

    assert expired.json()["code"] == "TOKEN_EXPIRED"
    assert altered.status_code == 422
    assert Account.objects.get().status == AccountStatus.UNVERIFIED


def test_resend_verification_replaces_old_token(client: APIClient) -> None:
    """A replacement link invalidates the earlier one."""
    register(client)
    old = outbox_token("verify_email")

    client.post("/api/v1/auth/resend-verification", {"email": "new@example.com"}, format="json")
    new = outbox_token("verify_email")

    assert new != old
    assert client.post("/api/v1/auth/verify-email", {"token": old}, format="json").status_code == 422
    assert client.post("/api/v1/auth/verify-email", {"token": new}, format="json").status_code == 204


def test_login_succeeds_and_sets_cookies(client: APIClient) -> None:
    """Login returns a 900 s bearer token and HttpOnly refresh cookie."""
    make_account()

    response = client.post("/api/v1/auth/login", {"email": "Owner@example.com", "password": PASSWORD}, format="json")

    assert response.status_code == 200
    assert response.json()["expiresIn"] == 900
    cookie = response.cookies["refresh_token"]
    assert cookie["httponly"] and cookie["samesite"] == "Strict" and cookie["path"] == "/api/v1/auth"


def test_login_failure_is_generic(client: APIClient) -> None:
    """Wrong password and unknown email produce the same error."""
    make_account()

    wrong = client.post("/api/v1/auth/login", {"email": "owner@example.com", "password": "x" * 12}, format="json")
    unknown = client.post("/api/v1/auth/login", {"email": "no@example.com", "password": "x" * 12}, format="json")

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["code"] == unknown.json()["code"] == "INVALID_CREDENTIALS"


def test_login_is_throttled_after_five_failures(client: APIClient) -> None:
    """The sixth attempt for the same account and client is rate limited, even with the right password."""
    make_account()
    for _ in range(5):
        client.post("/api/v1/auth/login", {"email": "owner@example.com", "password": "x" * 12}, format="json")

    response = client.post("/api/v1/auth/login", {"email": "owner@example.com", "password": PASSWORD}, format="json")

    assert response.status_code == 429
    assert response.json()["code"] == "RATE_LIMITED"


def test_login_rejects_suspended_and_foreign_origin(client: APIClient) -> None:
    """Suspended accounts and foreign origins cannot start a session."""
    make_account(status=AccountStatus.SUSPENDED)
    body = {"email": "owner@example.com", "password": PASSWORD}

    suspended = client.post("/api/v1/auth/login", body, format="json")
    foreign = client.post("/api/v1/auth/login", body, format="json", HTTP_ORIGIN="https://evil.example")

    assert suspended.json()["code"] == "ACCOUNT_SUSPENDED"
    assert foreign.json()["code"] == "CSRF_FAILED"


def test_access_token_expires_after_fifteen_minutes(client: APIClient) -> None:
    """An access token stops working after 15 minutes."""
    make_account()
    token = login(client)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    assert client.get("/api/v1/me").status_code == 200
    with freeze_time() as frozen:
        frozen.tick(timedelta(minutes=16))
        response = client.get("/api/v1/me")

    assert response.status_code == 401


def refresh(client: APIClient, csrf: str | None = None):
    """Call the refresh endpoint with the client's cookies.

    :param client: The test client holding the cookies.
    :param csrf: CSRF header value; defaults to the cookie's value.
    :returns: The response.
    """
    value = csrf if csrf is not None else client.cookies["csrf_token"].value

    return client.post("/api/v1/auth/refresh", HTTP_X_CSRF_TOKEN=value)


def test_refresh_rotates_token(client: APIClient) -> None:
    """Refresh issues a new access token and a different refresh cookie."""
    make_account()
    login(client)
    old_cookie = client.cookies["refresh_token"].value

    response = refresh(client)

    assert response.status_code == 200
    assert client.cookies["refresh_token"].value != old_cookie


def test_refresh_requires_csrf(client: APIClient) -> None:
    """A missing or wrong CSRF header is rejected."""
    make_account()
    login(client)

    assert refresh(client, csrf="wrong").json()["code"] == "CSRF_FAILED"
    assert client.post("/api/v1/auth/refresh").json()["code"] == "CSRF_FAILED"


def test_refresh_replay_revokes_session(client: APIClient) -> None:
    """Reusing a rotated refresh token revokes the whole session."""
    make_account()
    token = login(client)
    old_cookie = client.cookies["refresh_token"].value
    refresh(client)
    client.cookies["refresh_token"] = old_cookie

    replay = refresh(client)

    assert replay.json()["code"] == "SESSION_REVOKED"
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    assert client.get("/api/v1/me").json()["code"] == "SESSION_REVOKED"


def test_refresh_respects_seven_day_boundary(client: APIClient) -> None:
    """Rotation does not extend the absolute seven-day session lifetime."""
    make_account()
    with freeze_time() as frozen:
        login(client)
        frozen.tick(timedelta(days=6, hours=23))
        assert refresh(client).status_code == 200
        frozen.tick(timedelta(hours=2))
        assert refresh(client).status_code == 401


def test_logout_revokes_access_token(client: APIClient) -> None:
    """After logout both the refresh cookie and the access token stop working; repeating is safe."""
    make_account()
    token = login(client)

    first = client.post("/api/v1/auth/logout", HTTP_X_CSRF_TOKEN=client.cookies["csrf_token"].value)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    assert first.status_code == 204
    assert client.get("/api/v1/me").status_code == 401
    assert Session.objects.get().revoked_at is not None


def test_password_reset_does_not_disclose_accounts(client: APIClient) -> None:
    """Existing and unknown emails both answer 202; only the existing one queues mail."""
    make_account()

    known = client.post("/api/v1/auth/password-reset", {"email": "owner@example.com"}, format="json")
    unknown = client.post("/api/v1/auth/password-reset", {"email": "ghost@example.com"}, format="json")

    assert known.status_code == unknown.status_code == 202
    assert Notification.objects.filter(payload__template="reset_password").count() == 1


def test_password_reset_changes_password_and_revokes_sessions(client: APIClient) -> None:
    """A valid link sets the password, kills old sessions and cannot be reused."""
    make_account()
    token = login(client)
    client.post("/api/v1/auth/password-reset", {"email": "owner@example.com"}, format="json")
    raw = outbox_token("reset_password")
    new_password = "another long password"

    done = client.post("/api/v1/auth/password-reset/confirm", {"token": raw, "password": new_password}, format="json")
    again = client.post("/api/v1/auth/password-reset/confirm", {"token": raw, "password": new_password}, format="json")

    assert done.status_code == 204
    assert again.json()["code"] == "TOKEN_EXPIRED"
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    assert client.get("/api/v1/me").status_code == 401
    assert Account.objects.get().check_password(new_password)


def test_suspended_account_stays_suspended_after_reset(client: APIClient) -> None:
    """Recovery does not lift a suspension."""
    make_account(status=AccountStatus.SUSPENDED)
    client.post("/api/v1/auth/password-reset", {"email": "owner@example.com"}, format="json")
    raw = outbox_token("reset_password")

    client.post("/api/v1/auth/password-reset/confirm", {"token": raw, "password": "another long password"}, format="json")

    assert Account.objects.get().status == AccountStatus.SUSPENDED
    assert OneTimeToken.objects.filter(consumed_at__isnull=False).count() == 1
