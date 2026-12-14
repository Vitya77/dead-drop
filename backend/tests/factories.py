from django.utils import timezone
from rest_framework.test import APIClient

from identity.models import Account, AccountStatus
from identity.tokens import hash_secret

PASSWORD = "correct horse battery"


def make_account(
    email: str = "owner@example.com", status: str = AccountStatus.ACTIVE, password: str = PASSWORD, is_admin: bool = False
) -> Account:
    """Create an account directly in the database.

    :param email: Canonical email of the account.
    :param status: Lifecycle state to create it in.
    :param password: Plaintext password to hash.
    :param is_admin: Whether the account is an administrator.
    :returns: The saved account.
    """
    verified_at = timezone.now() if status != AccountStatus.UNVERIFIED else None
    account = Account(canonical_email=email, status=status, is_admin=is_admin, verified_at=verified_at)
    account.set_password(password)
    account.save()

    return account


def login(client: APIClient, email: str = "owner@example.com", password: str = PASSWORD) -> str:
    """Log in through the API and return the access token.

    :param client: The test client that keeps the refresh cookie.
    :param email: Account email.
    :param password: Account password.
    :returns: The bearer access token.
    """
    response = client.post("/api/v1/auth/login", {"email": email, "password": password}, format="json")

    return response.json()["accessToken"]


def authed_client(email: str = "owner@example.com", status: str = AccountStatus.ACTIVE) -> APIClient:
    """Create an account and return a client already carrying its access token.

    :param email: Account email.
    :param status: Lifecycle state of the created account.
    :returns: A client with the ``Authorization`` header set.
    """
    make_account(email, status)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {login(client, email)}")

    return client


def outbox_token(template: str) -> str:
    """Read the raw token of the latest queued email of a template.

    :param template: Email template name.
    :returns: The raw one-time token.
    """
    from notifications.models import Notification

    rows = Notification.objects.filter(payload__template=template).order_by("-created_at")

    return rows[0].payload["token"]


def token_hash(raw: str) -> str:
    """Hash a raw token the way the server stores it.

    :param raw: The raw token.
    :returns: Its stored hash.
    """
    return hash_secret(raw)


def relogin(client: APIClient, email: str = "owner@example.com") -> None:
    """Replace the client's expired access token with a fresh one.

    :param client: The authenticated test client.
    :param email: Account email.
    """
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {login(APIClient(), email)}")
