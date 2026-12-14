from celery import shared_task

from notifications import delivery


@shared_task(name="notifications.relay_outbox")
def relay_outbox() -> int:
    """Send due email notices and recover abandoned claims.

    :returns: Number of send attempts made.
    """
    return delivery.relay_outbox()
