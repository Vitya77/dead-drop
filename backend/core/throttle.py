from typing import Any

from django.core.cache import cache
from rest_framework.request import Request
from rest_framework.throttling import BaseThrottle

from core.constants import ACCOUNT_RATE_LIMIT, ANONYMOUS_RATE_LIMIT, RATE_WINDOW_SECONDS


class ClientRateThrottle(BaseThrottle):
    """Fixed-window request limit per authenticated account, or per client address when anonymous."""

    def allow_request(self, request: Request, view: Any) -> bool:
        """Count the request and decide whether it may proceed.

        :param request: The incoming request.
        :param view: The view handling it.
        :returns: ``False`` once the window's limit is exceeded.
        """
        account = getattr(request, "user", None)
        identity = f"account:{account.id}" if account is not None else f"ip:{self.get_ident(request)}"
        limit = ACCOUNT_RATE_LIMIT if account is not None else ANONYMOUS_RATE_LIMIT
        key = f"rl:api:{identity}"
        cache.add(key, 0, RATE_WINDOW_SECONDS)

        return cache.incr(key) <= limit

    def wait(self) -> float:
        """Tell the client how long to wait before retrying.

        :returns: Seconds until the window resets.
        """
        return float(RATE_WINDOW_SECONDS)
