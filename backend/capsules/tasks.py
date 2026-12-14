import uuid

from celery import shared_task
from django.conf import settings

from audit.services import touch_heartbeat
from capsules import engine


@shared_task(name="capsules.evaluate_due_capsules")
def evaluate_due_capsules() -> int:
    """Scan for due capsules and release the eligible ones.

    :returns: Number of capsules released by this scan.
    """
    if settings.MAINTENANCE_MODE:
        return 0
    released = engine.evaluate_due_capsules()
    touch_heartbeat("evaluation")

    return released


@shared_task(name="capsules.evaluate_capsule")
def evaluate_capsule(capsule_id: str) -> bool:
    """Evaluate a single capsule right after a relevant change.

    :param capsule_id: The capsule id.
    :returns: Whether this call released the capsule.
    """
    return engine.evaluate_capsule(uuid.UUID(capsule_id))
