from celery import shared_task
from django.conf import settings

from administration import retention


@shared_task(name="administration.run_retention")
def run_retention() -> dict[str, int]:
    """Purge data past its retention deadline.

    :returns: Rows removed per retention class.
    """
    if settings.MAINTENANCE_MODE:
        return {}

    return retention.run_retention()
