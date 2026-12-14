from celery import shared_task

from administration import retention


@shared_task(name="administration.run_retention")
def run_retention() -> dict[str, int]:
    """Purge data past its retention deadline.

    :returns: Rows removed per retention class.
    """
    return retention.run_retention()
