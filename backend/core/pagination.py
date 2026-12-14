import base64
import uuid
from datetime import datetime
from typing import Any

from django.db.models import Q, QuerySet
from rest_framework.request import Request

from core.errors import ApiError

DEFAULT_PAGE_LIMIT = 20
MAX_PAGE_LIMIT = 100


def _parse_limit(request: Request) -> int:
    """Read and validate the ``limit`` query parameter.

    :param request: The incoming request.
    :returns: The page size.
    :raises ApiError: ``MALFORMED_REQUEST`` when it is not an integer from 1 to 100.
    """
    raw = request.query_params.get("limit", str(DEFAULT_PAGE_LIMIT))
    if not raw.isdigit() or not 1 <= int(raw) <= MAX_PAGE_LIMIT:
        raise ApiError("MALFORMED_REQUEST", "limit must be an integer from 1 to 100.")

    return int(raw)


def _decode_cursor(raw: str) -> tuple[datetime, uuid.UUID]:
    """Decode an opaque cursor into its sort position.

    :param raw: The cursor string from the client.
    :returns: Timestamp and id of the last item of the previous page.
    :raises ApiError: ``MALFORMED_REQUEST`` for an invalid cursor.
    """
    try:
        stamp, item_id = base64.urlsafe_b64decode(raw.encode()).decode().split("|")
        return datetime.fromisoformat(stamp), uuid.UUID(item_id)
    except ValueError as exc:
        raise ApiError("MALFORMED_REQUEST", "Invalid cursor.") from exc


def paginate(queryset: QuerySet, time_field: str, request: Request) -> tuple[list[Any], str | None]:
    """Return one keyset page ordered newest first.

    :param queryset: Rows to page through.
    :param time_field: Timestamp column that defines the order together with ``id``.
    :param request: The incoming request carrying ``cursor`` and ``limit``.
    :returns: The page items and the cursor of the next page, if any.
    """
    limit = _parse_limit(request)
    cursor = request.query_params.get("cursor")
    if cursor:
        stamp, item_id = _decode_cursor(cursor)
        before = Q(**{f"{time_field}__lt": stamp}) | Q(**{time_field: stamp, "id__lt": item_id})
        queryset = queryset.filter(before)

    rows = list(queryset.order_by(f"-{time_field}", "-id")[: limit + 1])
    if len(rows) <= limit:
        return rows, None

    page = rows[:limit]
    last = page[-1]
    token = f"{getattr(last, time_field).isoformat()}|{last.id}"

    return page, base64.urlsafe_b64encode(token.encode()).decode()
