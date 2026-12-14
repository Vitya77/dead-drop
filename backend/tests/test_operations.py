import uuid
from datetime import timedelta

import pytest
from django.core.cache import cache
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from audit.models import Heartbeat, RecoveryRecord
from audit.reconcile import reconcile
from capsules import engine
from capsules.models import Capsule, GrantStatus, RecipientGrant, ReleaseCondition, ReleaseEvent
from capsules.tasks import evaluate_due_capsules
from identity.browser import client_ip
from identity.models import Account, AccountStatus
from notifications.models import Notification
from tests.factories import authed_client, make_account
from tests.test_engine import date_policy, make_active

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def clear_cache() -> None:
    """Reset rate-limit counters between tests."""
    cache.clear()


def test_authenticated_requests_are_rate_limited_per_account() -> None:
    """The 121st request within a minute is rejected with Retry-After."""
    client = authed_client()
    cache.clear()

    statuses = [client.get("/api/v1/me").status_code for _ in range(121)]

    assert statuses[:120] == [200] * 120 and statuses[120] == 429
    limited = client.get("/api/v1/me")
    assert limited.json()["code"] == "RATE_LIMITED" and limited["Retry-After"]


def test_ops_status_requires_token_and_reports_health(settings) -> None:
    """The ops interface is hidden without the token and flags stale or missing heartbeats."""
    settings.OPS_TOKEN = "s3cret-ops-token"
    client = APIClient()

    assert client.get("/api/v1/ops/status").status_code == 404
    assert client.get("/api/v1/ops/status", HTTP_X_OPS_TOKEN="wrong").status_code == 404

    before = client.get("/api/v1/ops/status", HTTP_X_OPS_TOKEN="s3cret-ops-token").json()
    evaluate_due_capsules()
    Heartbeat.objects.update_or_create(name="backup", defaults={"at": timezone.now() - timedelta(hours=25)})
    after = client.get("/api/v1/ops/status", HTTP_X_OPS_TOKEN="s3cret-ops-token").json()

    assert before["healthy"] == {"evaluation": False, "backup": False}
    assert after["healthy"] == {"evaluation": True, "backup": False}
    assert after["failedEmails"] == 0 and "message" not in str(after)


def test_ops_status_is_disabled_without_configured_token(settings) -> None:
    """With no OPS_TOKEN configured the endpoint does not exist."""
    settings.OPS_TOKEN = ""

    assert APIClient().get("/api/v1/ops/status", HTTP_X_OPS_TOKEN="").status_code == 404


def test_maintenance_mode_blocks_api_and_background_work(settings) -> None:
    """During reconciliation the API answers 503, health stays open and the scan does nothing."""
    owner = authed_client()
    capsule = make_active(owner, date_policy(timedelta(hours=1)))
    ReleaseCondition.objects.update(release_at=timezone.now() - timedelta(seconds=1))
    settings.MAINTENANCE_MODE = True

    assert owner.get("/api/v1/capsules").status_code == 503
    assert APIClient().get("/api/v1/health").status_code == 200
    assert evaluate_due_capsules() == 0
    assert Capsule.objects.get(pk=capsule["id"]).state == "ACTIVE"


def test_reconcile_keeps_known_release_without_new_notices() -> None:
    """A snapshot taken before release is brought forward to RELEASED with no extra notifications."""
    owner = authed_client()
    capsule = make_active(owner, date_policy(timedelta(hours=1)))
    ReleaseCondition.objects.update(release_at=timezone.now() - timedelta(seconds=1))
    engine.evaluate_capsule(uuid.UUID(capsule["id"]))
    notices = Notification.objects.count()
    ReleaseEvent.objects.all().delete()
    Capsule.objects.filter(pk=capsule["id"]).update(state="ACTIVE")

    changed = reconcile()

    assert changed["RELEASE_COMMITTED"] == 1
    assert Capsule.objects.get(pk=capsule["id"]).state == "RELEASED"
    assert Notification.objects.count() == notices
    assert reconcile()["RELEASE_COMMITTED"] == 0


def test_reconcile_reapplies_deletions_and_removals() -> None:
    """Deleted capsules, deleted accounts and removed access cannot be resurrected by a restore."""
    owner = authed_client()
    friend = authed_client("friend@example.com")
    gone = make_active(owner, date_policy(timedelta(days=3)))
    leaving = make_active(owner, date_policy(timedelta(days=4)))
    owner.delete(f"/api/v1/capsules/{gone['id']}")
    friend.post(f"/api/v1/received/{leaving['id']}/remove-access")
    friend.delete("/api/v1/me", {"password": "correct horse battery"}, format="json")
    Capsule.objects.filter(pk=gone["id"]).update(state="ACTIVE", deleted_at=None)
    RecipientGrant.objects.update(status=GrantStatus.INVITED)
    Account.objects.filter(canonical_email=None).update(status=AccountStatus.ACTIVE, canonical_email="friend@example.com")

    changed = reconcile()

    assert changed["CAPSULE_DELETED"] == 1 and changed["ACCESS_REMOVED"] >= 1 and changed["ACCOUNT_DELETED"] == 1
    assert Capsule.objects.get(pk=gone["id"]).state == "DELETED"
    assert RecipientGrant.objects.get(capsule_id=leaving["id"]).status == GrantStatus.REMOVED
    assert Account.objects.get(status="DELETED").canonical_email is None


def test_reconcile_denies_release_whose_data_is_absent() -> None:
    """Release evidence for a missing capsule changes nothing, so access stays denied."""
    RecoveryRecord.objects.create(kind="RELEASE_COMMITTED", capsule_ref=uuid.uuid4(), activation_ref=uuid.uuid4(), event_ref=uuid.uuid4())

    assert reconcile()["RELEASE_COMMITTED"] == 0


def test_client_ip_uses_proxy_header_only_when_trusted(settings) -> None:
    """Behind the trusted proxy the real client address is used; otherwise the header is ignored."""
    request = RequestFactory().get("/", HTTP_X_FORWARDED_FOR="9.9.9.9, 1.2.3.4", REMOTE_ADDR="10.0.0.1")

    settings.TRUST_PROXY = False
    assert client_ip(request) == "10.0.0.1"
    settings.TRUST_PROXY = True
    assert client_ip(request) == "1.2.3.4"
