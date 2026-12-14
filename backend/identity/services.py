import uuid
from datetime import datetime, timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from core.emails import canonicalize_email
from core.errors import ApiError
from identity.constants import (
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    RESET_TOKEN_TTL,
    SESSION_MAX_AGE,
    VERIFY_TOKEN_TTL,
)
from identity.models import Account, AccountStatus, OneTimeToken, RefreshToken, Session, TokenPurpose
from identity.tokens import encode_access_token, generate_secret, hash_secret
from notifications.services import queue_account_email

LOGIN_SESSION_ACCOUNT_STATES = (AccountStatus.UNVERIFIED, AccountStatus.ACTIVE)


def validate_password(password: str) -> None:
    """Enforce the MVP password length policy.

    :param password: The candidate password.
    :raises ApiError: ``WEAK_PASSWORD`` when the length is outside 12-128 characters.
    """
    if not PASSWORD_MIN_LENGTH <= len(password) <= PASSWORD_MAX_LENGTH:
        raise ApiError(
            "WEAK_PASSWORD",
            f"Password must be {PASSWORD_MIN_LENGTH}-{PASSWORD_MAX_LENGTH} characters long.",
            errors=[{"field": "/password", "code": "WEAK_PASSWORD", "message": "Password is too short."}],
        )


def is_valid_email(email: str) -> bool:
    """Check that a string is a syntactically valid email address.

    :param email: The candidate address.
    :returns: Whether it passes Django's email validation.
    """
    try:
        validate_email(email)
    except DjangoValidationError:
        return False

    return True


def issue_one_time_token(account: Account, purpose: str, ttl: timedelta) -> str:
    """Create a fresh single-use token and invalidate earlier ones of the same purpose.

    :param account: The account the token belongs to.
    :param purpose: A ``TokenPurpose`` value.
    :param ttl: How long the token stays valid.
    :returns: The raw token to put in the email; only its hash is stored.
    """
    now = timezone.now()
    OneTimeToken.objects.filter(account=account, purpose=purpose, consumed_at__isnull=True).update(consumed_at=now)
    raw = generate_secret()
    OneTimeToken.objects.create(account=account, purpose=purpose, token_hash=hash_secret(raw), expires_at=now + ttl)

    return raw


@transaction.atomic
def register(email: str, password: str, display_name: str) -> None:
    """Create an unverified account and queue its verification email.

    A duplicate canonical email silently does nothing so responses never reveal registration.

    :param email: Address as entered by the person.
    :param password: Plaintext password.
    :param display_name: Optional display name.
    :raises ApiError: ``WEAK_PASSWORD`` or ``VALIDATION_FAILED`` for unacceptable input.
    """
    canonical = canonicalize_email(email)
    if not is_valid_email(canonical):
        raise ApiError("VALIDATION_FAILED", errors=[{"field": "/email", "code": "INVALID", "message": "Invalid email."}])
    validate_password(password)

    if Account.objects.filter(canonical_email=canonical).exists():
        return

    account = Account(canonical_email=canonical, display_name=display_name)
    account.set_password(password)
    account.save()
    send_verification_email(account)


def send_verification_email(account: Account) -> None:
    """Issue a verification token and queue the email.

    :param account: The unverified account.
    """
    raw = issue_one_time_token(account, TokenPurpose.VERIFY_EMAIL, VERIFY_TOKEN_TTL)
    queue_account_email(account.canonical_email, "verify_email", token=raw)


@transaction.atomic
def resend_verification(email: str) -> None:
    """Queue a replacement verification link for an unverified account, if one exists.

    :param email: Address as entered by the person.
    """
    account = Account.objects.filter(
        canonical_email=canonicalize_email(email), status=AccountStatus.UNVERIFIED
    ).first()
    if account is not None:
        send_verification_email(account)


def _consume_token(raw: str, purpose: str) -> OneTimeToken:
    """Atomically consume a valid single-use token.

    :param raw: The raw token from the link.
    :param purpose: The ``TokenPurpose`` the token must have.
    :returns: The consumed token with its account loaded.
    :raises ApiError: ``TOKEN_EXPIRED`` when the token is unknown, expired, altered or used.
    """
    now = timezone.now()
    token = OneTimeToken.objects.select_related("account").filter(token_hash=hash_secret(raw), purpose=purpose).first()
    if token is None:
        raise ApiError("TOKEN_EXPIRED")

    consumed = OneTimeToken.objects.filter(
        pk=token.pk, consumed_at__isnull=True, expires_at__gt=now
    ).update(consumed_at=now)
    if not consumed:
        raise ApiError("TOKEN_EXPIRED")

    return token


@transaction.atomic
def verify_email(raw_token: str) -> None:
    """Mark the account behind a valid verification token as verified.

    :param raw_token: The raw token from the verification link.
    :raises ApiError: ``TOKEN_EXPIRED`` for bad tokens, ``EMAIL_ALREADY_VERIFIED`` when already verified.
    """
    token = _consume_token(raw_token, TokenPurpose.VERIFY_EMAIL)
    account = Account.objects.select_for_update().get(pk=token.account_id)

    if account.status == AccountStatus.ACTIVE:
        raise ApiError("EMAIL_ALREADY_VERIFIED")
    if account.status != AccountStatus.UNVERIFIED:
        raise ApiError("TOKEN_EXPIRED")

    account.status = AccountStatus.ACTIVE
    account.verified_at = timezone.now()
    account.save(update_fields=["status", "verified_at"])


@transaction.atomic
def request_password_reset(email: str) -> None:
    """Queue a recovery email when the account exists; otherwise do nothing.

    :param email: Address as entered by the person.
    """
    account = Account.objects.filter(canonical_email=canonicalize_email(email)).exclude(
        status=AccountStatus.DELETED
    ).first()
    if account is None:
        return

    raw = issue_one_time_token(account, TokenPurpose.RESET_PASSWORD, RESET_TOKEN_TTL)
    queue_account_email(account.canonical_email, "reset_password", token=raw)


def revoke_sessions(account_id: uuid.UUID) -> None:
    """Revoke every live session of an account.

    :param account_id: The account whose sessions must stop authorizing.
    """
    Session.objects.filter(account_id=account_id, revoked_at__isnull=True).update(revoked_at=timezone.now())


@transaction.atomic
def reset_password(raw_token: str, new_password: str) -> None:
    """Change the password through a recovery link and revoke all sessions.

    Suspension and capsule state are deliberately untouched.

    :param raw_token: The raw token from the recovery link.
    :param new_password: The new plaintext password.
    :raises ApiError: ``WEAK_PASSWORD`` or ``TOKEN_EXPIRED``.
    """
    validate_password(new_password)
    token = _consume_token(raw_token, TokenPurpose.RESET_PASSWORD)
    account = Account.objects.select_for_update().get(pk=token.account_id)
    if account.status == AccountStatus.DELETED:
        raise ApiError("TOKEN_EXPIRED")

    account.set_password(new_password)
    account.save(update_fields=["password_hash"])
    revoke_sessions(account.id)


def authenticate(email: str, password: str) -> Account:
    """Check credentials and the account state allowed to log in.

    :param email: Address as entered by the person.
    :param password: Plaintext password.
    :returns: The authenticated account.
    :raises ApiError: ``INVALID_CREDENTIALS`` or ``ACCOUNT_SUSPENDED``.
    """
    account = Account.objects.filter(canonical_email=canonicalize_email(email)).first()
    if account is None or account.status == AccountStatus.DELETED or not account.check_password(password):
        raise ApiError("INVALID_CREDENTIALS")
    if account.status == AccountStatus.SUSPENDED:
        raise ApiError("ACCOUNT_SUSPENDED")

    return account


def _new_refresh_token(session: Session) -> str:
    """Store a fresh refresh token for a session.

    :param session: The session the token belongs to.
    :returns: The raw token for the cookie.
    """
    raw = generate_secret()
    RefreshToken.objects.create(session=session, token_hash=hash_secret(raw))

    return raw


@transaction.atomic
def start_session(account: Account, now: datetime | None = None) -> tuple[str, str]:
    """Create a session with its first refresh token and an access token.

    :param account: The authenticated account.
    :param now: Login time; defaults to the current time.
    :returns: ``(access_token, refresh_token)``.
    """
    issued_at = now or timezone.now()
    session = Session.objects.create(account=account, expires_at=issued_at + SESSION_MAX_AGE)
    refresh = _new_refresh_token(session)

    return encode_access_token(account.id, session.id, issued_at), refresh


def _rotate(raw_refresh: str) -> tuple[str, str] | None:
    """Consume a refresh token and issue its replacement inside one transaction.

    :param raw_refresh: The raw refresh token from the cookie.
    :returns: ``(access_token, new_refresh_token)``, or ``None`` when the session must be treated as revoked.
    """
    token = RefreshToken.objects.select_for_update().select_related("session__account").filter(
        token_hash=hash_secret(raw_refresh)
    ).first()
    if token is None:
        return None

    session = token.session
    if token.used_at is not None:
        revoke_sessions_of(session)
        return None
    if session.revoked_at is not None or session.expires_at <= timezone.now():
        return None
    if session.account.status not in LOGIN_SESSION_ACCOUNT_STATES:
        return None

    token.used_at = timezone.now()
    token.save(update_fields=["used_at"])
    new_refresh = _new_refresh_token(session)

    return encode_access_token(session.account_id, session.id), new_refresh


def revoke_sessions_of(session: Session) -> None:
    """Revoke a single session.

    :param session: The session to revoke.
    """
    Session.objects.filter(pk=session.pk, revoked_at__isnull=True).update(revoked_at=timezone.now())


def refresh(raw_refresh: str) -> tuple[str, str]:
    """Rotate a refresh token; replaying a consumed one revokes its session.

    :param raw_refresh: The raw refresh token from the cookie.
    :returns: ``(access_token, new_refresh_token)``.
    :raises ApiError: ``SESSION_REVOKED`` when the token is unknown, reused, expired or revoked.
    """
    with transaction.atomic():
        result = _rotate(raw_refresh)
    if result is None:
        raise ApiError("SESSION_REVOKED")

    return result


def logout(raw_refresh: str) -> None:
    """Revoke the session behind a refresh token; unknown tokens are ignored.

    :param raw_refresh: The raw refresh token from the cookie.
    """
    token = RefreshToken.objects.select_related("session").filter(token_hash=hash_secret(raw_refresh)).first()
    if token is not None:
        revoke_sessions_of(token.session)
