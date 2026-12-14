import uuid

from django.contrib.auth.hashers import check_password, make_password
from django.db import models
from django.db.models import Q


class AccountStatus(models.TextChoices):
    """Lifecycle state of an account."""

    UNVERIFIED = "UNVERIFIED"
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    DELETED = "DELETED"


class Account(models.Model):
    """A person's identity and account-wide inactivity baseline."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    canonical_email = models.CharField(max_length=254, unique=True, null=True)
    display_name = models.CharField(max_length=80, blank=True, default="")
    password_hash = models.CharField(max_length=256, null=True)
    status = models.CharField(max_length=12, choices=AccountStatus.choices, default=AccountStatus.UNVERIFIED)
    verified_at = models.DateTimeField(null=True)
    last_check_in_at = models.DateTimeField(null=True)
    is_admin = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True)
    purge_due_at = models.DateTimeField(null=True)

    def set_password(self, raw_password: str) -> None:
        """Store an adaptive salted hash of the password.

        :param raw_password: The plaintext password to hash.
        """
        self.password_hash = make_password(raw_password)

    def check_password(self, raw_password: str) -> bool:
        """Compare a plaintext password with the stored hash.

        :param raw_password: The plaintext password to verify.
        :returns: Whether the password matches; always false for tombstones.
        """
        if not self.password_hash:
            return False

        return check_password(raw_password, self.password_hash)


class Session(models.Model):
    """A revocable login family with an absolute expiry."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name="sessions")
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True)


class RefreshToken(models.Model):
    """Hash of a rotating refresh token; reuse of a consumed one revokes the session."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(Session, on_delete=models.CASCADE, related_name="refresh_tokens")
    token_hash = models.CharField(max_length=64, unique=True)
    issued_at = models.DateTimeField(auto_now_add=True)
    used_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["session"], condition=Q(used_at__isnull=True), name="one_unused_refresh_token_per_session"
            )
        ]


class TokenPurpose(models.TextChoices):
    """What a one-time email token authorizes."""

    VERIFY_EMAIL = "VERIFY_EMAIL"
    RESET_PASSWORD = "RESET_PASSWORD"


class OneTimeToken(models.Model):
    """Single-use email verification or password recovery token, stored as a hash."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name="one_time_tokens")
    purpose = models.CharField(max_length=16, choices=TokenPurpose.choices)
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True)
