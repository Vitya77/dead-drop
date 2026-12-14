import smtplib
from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone
from freezegun import freeze_time
from rest_framework.test import APIClient

from notifications import delivery
from notifications.models import EmailAttempt, Notification
from tests.factories import authed_client
from tests.test_capsules import activate, create, full_body

pytestmark = pytest.mark.django_db


def queue_verification(email: str = "user@example.com") -> Notification:
    """Register an account so one verification email is queued.

    :param email: Address to register.
    :returns: The queued outbox row.
    """
    APIClient().post("/api/v1/auth/register", {"email": email, "password": "correct horse battery"}, format="json")

    return Notification.objects.get(payload__template="verify_email")


def fail_with(monkeypatch: pytest.MonkeyPatch, error: Exception) -> None:
    """Make every SMTP send raise an error.

    :param monkeypatch: The pytest monkeypatch fixture.
    :param error: The exception to raise.
    """

    def raiser(*args: object, **kwargs: object) -> None:
        """Raise the configured error.

        :param args: Ignored.
        :param kwargs: Ignored.
        :raises Exception: always.
        """
        raise error

    monkeypatch.setattr("notifications.delivery.send_mail", raiser)


def test_successful_delivery_marks_notice_accepted_and_drops_token() -> None:
    """A sent email is ACCEPTED, contains the link and the raw token is wiped afterwards."""
    notification = queue_verification()
    token = notification.payload["token"]

    assert delivery.relay_outbox() == 1

    notification.refresh_from_db()
    assert notification.status == "ACCEPTED" and notification.payload == {}
    assert len(mail.outbox) == 1 and token in mail.outbox[0].body
    assert delivery.relay_outbox() == 0


def test_transient_failures_follow_the_retry_schedule(monkeypatch: pytest.MonkeyPatch) -> None:
    """Attempts happen at 0, 5 min, 30 min, 2 h and 24 h from the first attempt, then FAILED."""
    fail_with(monkeypatch, ConnectionRefusedError())
    with freeze_time("2030-01-01T00:00:00Z") as frozen:
        notification = queue_verification()
        offsets = [timedelta(0), timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2), timedelta(hours=24)]

        for index, offset in enumerate(offsets):
            frozen.move_to(notification.cycle_started_at + offset)
            assert delivery.relay_outbox() == 1
            notification.refresh_from_db()
            if index < 4:
                assert notification.status == "PENDING"
                assert notification.next_attempt_at == notification.cycle_started_at + offsets[index + 1]

        assert notification.status == "FAILED"
        frozen.tick(timedelta(days=2))
        assert delivery.relay_outbox() == 0
    assert EmailAttempt.objects.count() == 5


def test_outage_makes_one_catch_up_attempt_instead_of_bursting(monkeypatch: pytest.MonkeyPatch) -> None:
    """After a long outage a single next attempt is made, not one per missed slot."""
    fail_with(monkeypatch, ConnectionRefusedError())
    with freeze_time("2030-01-01T00:00:00Z") as frozen:
        notification = queue_verification()
        delivery.relay_outbox()
        frozen.tick(timedelta(hours=3))

        assert delivery.relay_outbox() == 1
        assert delivery.relay_outbox() == 0
        notification.refresh_from_db()
        assert EmailAttempt.objects.count() == 2 and notification.status == "PENDING"


def test_permanent_rejection_fails_immediately(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 5xx SMTP answer ends automatic retries."""
    fail_with(monkeypatch, smtplib.SMTPResponseException(550, b"no such user"))
    notification = queue_verification()

    delivery.relay_outbox()

    notification.refresh_from_db()
    assert notification.status == "FAILED" and EmailAttempt.objects.get().outcome == "PERMANENT"


def test_abandoned_claim_is_recovered_and_consumes_an_attempt() -> None:
    """A claim whose lease expired is treated as an ambiguous failure and rescheduled."""
    with freeze_time("2030-01-01T00:00:00Z") as frozen:
        notification = queue_verification()
        assert len(delivery.claim_due()) == 1
        notification.refresh_from_db()
        assert notification.status == "IN_FLIGHT" and delivery.claim_due() == []

        frozen.tick(timedelta(minutes=6))
        assert delivery.recover_expired_claims() == 1

        notification.refresh_from_db()
        assert notification.status == "PENDING" and EmailAttempt.objects.get().outcome == "UNKNOWN"


def test_notice_for_deleted_capsule_is_suppressed_not_sent() -> None:
    """Work made obsolete by deletion is suppressed instead of delivered."""
    owner = authed_client()
    capsule = activate(owner, create(owner)).json()
    Notification.objects.filter(kind="INVITATION", channel="EMAIL").update(status="PENDING")
    owner.delete(f"/api/v1/capsules/{capsule['id']}")
    Notification.objects.filter(kind="INVITATION", channel="EMAIL").update(status="PENDING", next_attempt_at=timezone.now())

    delivery.relay_outbox()

    assert Notification.objects.get(kind="INVITATION", channel="EMAIL").status == "SUPPRESSED"
    assert mail.outbox == []


def test_emails_never_contain_capsule_text() -> None:
    """Invitation emails carry a generic notice and an app link, no title or message."""
    owner = authed_client()
    activate(owner, create(owner, full_body(message="top secret words", title="Secret title")))

    delivery.relay_outbox()

    assert len(mail.outbox) == 1
    text = mail.outbox[0].subject + mail.outbox[0].body
    assert "top secret words" not in text and "Secret title" not in text


def test_retry_cycle_is_fresh_and_deduplicated(monkeypatch: pytest.MonkeyPatch) -> None:
    """An administrator retry only starts for FAILED notices and gets its own five-attempt budget."""
    fail_with(monkeypatch, smtplib.SMTPResponseException(550, b"x"))
    notification = queue_verification()
    delivery.relay_outbox()

    assert delivery.start_retry_cycle(notification.id) is True
    assert delivery.start_retry_cycle(notification.id) is False
    notification.refresh_from_db()

    assert notification.retry_cycle == 2 and notification.status == "PENDING"


def test_broker_outage_does_not_fail_the_request(monkeypatch: pytest.MonkeyPatch, django_capture_on_commit_callbacks) -> None:
    """A dead broker must not turn a committed registration into an error; the outbox row stays pending."""

    def broken_delay(*args: object, **kwargs: object) -> None:
        """Simulate an unreachable Redis.

        :param args: Ignored.
        :param kwargs: Ignored.
        :raises ConnectionError: always.
        """
        raise ConnectionError("redis down")

    monkeypatch.setattr("notifications.tasks.relay_outbox.delay", broken_delay)

    with django_capture_on_commit_callbacks(execute=True):
        response = APIClient().post(
            "/api/v1/auth/register", {"email": "u@example.com", "password": "correct horse battery"}, format="json"
        )

    assert response.status_code == 202
    assert Notification.objects.get().status == "PENDING"
