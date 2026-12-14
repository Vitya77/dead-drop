from django.core.cache import cache

from core.errors import ApiError


def hit(scope: str, identity: str, limit: int, window_seconds: int) -> None:
    """Count one request against a fixed window and reject when over the limit.

    :param scope: Name of the protected operation.
    :param identity: Client or account the limit applies to.
    :param limit: Requests allowed in one window.
    :param window_seconds: Window length in seconds.
    :raises ApiError: ``RATE_LIMITED`` when the limit is exceeded.
    """
    key = f"rl:{scope}:{identity}"
    cache.add(key, 0, window_seconds)
    count = cache.incr(key)
    if count > limit:
        raise ApiError("RATE_LIMITED", headers={"Retry-After": str(window_seconds)})


def failures(scope: str, identity: str) -> int:
    """Return how many failures were recorded in the current window.

    :param scope: Name of the protected operation.
    :param identity: Client or account the counter belongs to.
    :returns: The current failure count.
    """
    return cache.get(f"rl:{scope}:{identity}", 0)


def record_failure(scope: str, identity: str, window_seconds: int) -> None:
    """Record one failed attempt without checking the limit.

    :param scope: Name of the protected operation.
    :param identity: Client or account the counter belongs to.
    :param window_seconds: Window length in seconds.
    """
    key = f"rl:{scope}:{identity}"
    cache.add(key, 0, window_seconds)
    cache.incr(key)


def reset(scope: str, identity: str) -> None:
    """Clear a failure counter after a success.

    :param scope: Name of the protected operation.
    :param identity: Client or account the counter belongs to.
    """
    cache.delete(f"rl:{scope}:{identity}")
