import hashlib
import json
import uuid
from collections.abc import Callable
from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone

from capsules.constants import IDEMPOTENCY_TTL
from capsules.models import IdempotencyRecord
from core.errors import ApiError
from identity.models import Account

Result = tuple[int, dict[str, Any], dict[str, str]]


def fingerprint(method: str, path: str, body: Any, if_match: str | None) -> str:
    """Hash everything that identifies a replayable request.

    :param method: HTTP method.
    :param path: Request path.
    :param body: Parsed request body.
    :param if_match: Value of the ``If-Match`` header, if any.
    :returns: Hex digest.
    """
    canonical = json.dumps([method, path, body, if_match], sort_keys=True, default=str)

    return hashlib.sha256(canonical.encode()).hexdigest()


def _parse_key(key: str) -> str:
    """Validate the format of an ``Idempotency-Key`` header.

    :param key: The raw header value.
    :returns: The normalized UUID string.
    :raises ApiError: ``MALFORMED_REQUEST`` when it is not a UUID.
    """
    try:
        return str(uuid.UUID(key))
    except ValueError as exc:
        raise ApiError("MALFORMED_REQUEST", "Idempotency-Key must be a UUID.") from exc


def _replay(account: Account, key: str, request_hash: str) -> Result | None:
    """Return the stored result of an earlier identical request.

    :param account: The caller.
    :param key: Normalized idempotency key.
    :param request_hash: Fingerprint of the current request.
    :returns: The original ``(status, body, headers)``, or ``None`` when the key is unused or expired.
    :raises ApiError: ``IDEMPOTENCY_KEY_REUSED`` when the fingerprint differs.
    """
    record = IdempotencyRecord.objects.select_for_update().filter(account=account, key=key).first()
    if record is None:
        return None
    if record.expires_at <= timezone.now():
        record.delete()
        return None
    if record.request_hash != request_hash:
        raise ApiError("IDEMPOTENCY_KEY_REUSED")

    return record.response_status, record.response_snapshot["body"], record.response_snapshot["headers"]


def run_idempotent(
    account: Account,
    key: str | None,
    operation: str,
    request_hash: str,
    action: Callable[[], tuple[Result, uuid.UUID | None]],
) -> Result:
    """Execute an action once per idempotency key, committing the result and replay record together.

    :param account: The caller.
    :param key: The ``Idempotency-Key`` header value, if sent.
    :param operation: Name of the operation for bookkeeping.
    :param request_hash: Fingerprint of the current request.
    :param action: Performs the domain change; returns the result and the affected resource id.
    :returns: ``(status, body, headers)`` of the original or replayed execution.
    """
    if key is None:
        return action()[0]

    normalized = _parse_key(key)
    for _ in range(2):
        try:
            with transaction.atomic():
                replayed = _replay(account, normalized, request_hash)
                if replayed is not None:
                    return replayed
                result, resource = action()
                IdempotencyRecord.objects.create(
                    account=account,
                    key=normalized,
                    operation=operation,
                    resource_ref=resource,
                    request_hash=request_hash,
                    response_status=result[0],
                    response_snapshot={"body": result[1], "headers": result[2]},
                    expires_at=timezone.now() + IDEMPOTENCY_TTL,
                )
                return result
        except IntegrityError:
            continue

    raise ApiError("IDEMPOTENCY_KEY_REUSED")
