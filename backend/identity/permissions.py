from rest_framework.request import Request

from core.errors import ApiError
from identity.models import Account, AccountStatus


def current_account(request: Request) -> Account:
    """Return the authenticated account of a request.

    :param request: The incoming request.
    :returns: The account behind the bearer token.
    :raises ApiError: ``AUTHENTICATION_REQUIRED`` when the request is anonymous.
    """
    if request.user is None:
        raise ApiError("AUTHENTICATION_REQUIRED")

    return request.user


def require_verified(account: Account) -> Account:
    """Ensure an account may participate in capsules.

    :param account: The authenticated account.
    :returns: The same account.
    :raises ApiError: ``EMAIL_NOT_VERIFIED`` or ``ACCOUNT_SUSPENDED`` when participation is not allowed.
    """
    if account.status == AccountStatus.UNVERIFIED:
        raise ApiError("EMAIL_NOT_VERIFIED")
    if account.status != AccountStatus.ACTIVE:
        raise ApiError("ACCOUNT_SUSPENDED")

    return account


def verified_account(request: Request) -> Account:
    """Return the authenticated account after checking it may participate.

    :param request: The incoming request.
    :returns: The verified, active account.
    :raises ApiError: when the request is anonymous or the account may not participate.
    """
    return require_verified(current_account(request))
