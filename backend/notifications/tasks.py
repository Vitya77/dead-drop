from celery import shared_task
from django.conf import settings

from audit.services import touch_heartbeat
from notifications import delivery


@shared_task(name="notifications.relay_outbox")
def relay_outbox() -> int:
    """Send due email notices and recover abandoned claims.

    :returns: Number of send attempts made.
    """
    if settings.MAINTENANCE_MODE:
        return 0
    sent = delivery.relay_outbox()
    touch_heartbeat("outbox")

    return sent
