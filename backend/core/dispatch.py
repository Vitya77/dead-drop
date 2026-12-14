import logging
from typing import Any

logger = logging.getLogger(__name__)


def dispatch(task: Any, *args: str) -> None:
    """Publish a Celery task without letting a broker failure break the caller.

    Pending work stays in PostgreSQL, so the periodic scan republishes anything lost here.

    :param task: The Celery task.
    :param args: Task arguments; identifiers only, never capsule text.
    """
    try:
        task.delay(*args)
    except Exception:
        logger.exception("Task dispatch failed task=%s", getattr(task, "name", task))
