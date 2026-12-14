import uuid

from celery import shared_task

from capsules import engine


@shared_task(name="capsules.evaluate_due_capsules")
def evaluate_due_capsules() -> int:
    """Scan for due capsules and release the eligible ones.

    :returns: Number of capsules released by this scan.
    """
    return engine.evaluate_due_capsules()


@shared_task(name="capsules.evaluate_capsule")
def evaluate_capsule(capsule_id: str) -> bool:
    """Evaluate a single capsule right after a relevant change.

    :param capsule_id: The capsule id.
    :returns: Whether this call released the capsule.
    """
    return engine.evaluate_capsule(uuid.UUID(capsule_id))
