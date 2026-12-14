from datetime import datetime


def iso(moment: datetime | None) -> str | None:
    """Format an instant as ISO 8601 UTC with a ``Z`` suffix.

    :param moment: The instant, or ``None``.
    :returns: The formatted string, or ``None`` when no instant was given.
    """
    if moment is None:
        return None

    return moment.isoformat().replace("+00:00", "Z")
