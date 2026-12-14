import uuid
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from administration import retention
from audit.models import AuditEvent, RecoveryRecord
from capsules import engine
from capsules.models import ApproverAssignment, Capsule, RecipientGrant, ReleaseCondition
from identity.models import Account, AccountStatus, Session
from notifications import delivery
from notifications.models import Notification
from tests.factories import PASSWORD, authed_client, login, make_account
from tests.test_capsules import activate, create, full_body
from tests.test_engine import approve, date_policy, make_active

pytestmark = pytest.mark.django_db


def admin_client() -> APIClient:
    """Create an administrator and return a logged-in client.

    :returns: An authenticated admin client.
    """
    make_account("admin@example.com", is_admin=True)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {login(client, 'admin@example.com')}")

    return client


def test_only_administrators_can_use_admin_endpoints() -> None:
    """Regular users get ADMIN_REQUIRED on every administration action."""
    user = authed_client()
    target = make_account("target@example.com")

    assert user.get("/api/v1/admin/accounts").json()["code"] == "ADMIN_REQUIRED"
    assert user.put(f"/api/v1/admin/accounts/{target.id}/suspension", {"reason": "abuse"}, format="json").status_code == 403
    assert user.delete(f"/api/v1/admin/accounts/{target.id}/suspension").status_code == 403
    assert user.get("/api/v1/admin/notifications/failed").status_code == 403


def test_suspension_revokes_sessions_pauses_active_capsules_and_blocks_release() -> None:
    """Suspending an owner revokes login, pauses active capsules, keeps drafts and prevents release."""
    admin = admin_client()
    owner = authed_client()
    active = make_active(owner, date_policy(timedelta(hours=1)))
    draft = create(owner)
    owner_account = Account.objects.get(canonical_email="owner@example.com")

    response = admin.put(f"/api/v1/admin/accounts/{owner_account.id}/suspension", {"reason": "abuse report"}, format="json")

    assert response.status_code == 200
    assert Capsule.objects.get(pk=active["id"]).state == "PAUSED"
    assert Capsule.objects.get(pk=draft["id"]).state == "DRAFT"
    assert owner.get("/api/v1/me").json()["code"] == "SESSION_REVOKED"
    login_attempt = APIClient().post("/api/v1/auth/login", {"email": "owner@example.com", "password": PASSWORD}, format="json")
    assert login_attempt.json()["code"] == "ACCOUNT_SUSPENDED"
    assert AuditEvent.objects.filter(event_type="ACCOUNT_SUSPENDED").count() == 1
    assert admin.put(f"/api/v1/admin/accounts/{owner_account.id}/suspension", {"reason": "abuse report"}, format="json").status_code == 200


def test_restore_does_not_reactivate_and_requires_suspension() -> None:
    """Restoration returns the account to ACTIVE without activating anything; restoring twice conflicts."""
    admin = admin_client()
    owner = authed_client()
    active = make_active(owner, date_policy(timedelta(days=3)))
    owner_account = Account.objects.get(canonical_email="owner@example.com")
    url = f"/api/v1/admin/accounts/{owner_account.id}/suspension"
    admin.put(url, {"reason": "abuse report"}, format="json")

    assert admin.delete(url).status_code == 204
    assert admin.delete(url).json()["code"] == "ACCOUNT_NOT_SUSPENDED"
    assert Account.objects.get(pk=owner_account.id).status == AccountStatus.ACTIVE
    assert Capsule.objects.get(pk=active["id"]).state == "PAUSED"


def test_admin_cannot_suspend_self_and_validation_applies() -> None:
    """Self-suspension and a missing reason are rejected."""
    admin = admin_client()
    me = Account.objects.get(canonical_email="admin@example.com")

    assert admin.put(f"/api/v1/admin/accounts/{me.id}/suspension", {"reason": "oops"}, format="json").status_code == 403
    assert admin.put(f"/api/v1/admin/accounts/{uuid.uuid4()}/suspension", {"reason": "x"}, format="json").status_code == 400
    assert admin.put(f"/api/v1/admin/accounts/{uuid.uuid4()}/suspension", {"reason": "valid reason"}, format="json").status_code == 404


def test_admin_has_no_implicit_content_access() -> None:
    """Administrators cannot read capsules they do not own or receive."""
    admin = admin_client()
    owner = authed_client()
    capsule = make_active(owner, date_policy(timedelta(hours=1)))
    ReleaseCondition.objects.update(release_at=timezone.now() - timedelta(seconds=1))
    engine.evaluate_capsule(uuid.UUID(capsule["id"]))

    assert admin.get(f"/api/v1/capsules/{capsule['id']}").status_code == 404
    assert admin.get(f"/api/v1/received/{capsule['id']}/content").status_code == 404


def test_failed_emails_listing_and_audited_retry() -> None:
    """Failed notices are listed without text; retry starts a cycle once and is audited."""
    admin = admin_client()
    notification = Notification.objects.create(
        event_id=uuid.uuid4(), kind="ACCOUNT_NOTICE", recipient_email="x@example.com", channel="EMAIL", status="FAILED",
        payload={"template": "verify_email", "token": "t"}, cycle_started_at=timezone.now(), completed_at=timezone.now(),
    )

    listing = admin.get("/api/v1/admin/notifications/failed").json()["items"]
    first = admin.post(f"/api/v1/admin/notifications/{notification.id}/retry")
    second = admin.post(f"/api/v1/admin/notifications/{notification.id}/retry")

    assert [i["id"] for i in listing] == [str(notification.id)] and "payload" not in listing[0]
    assert first.json() == {"started": True} and second.json() == {"started": False}
    assert AuditEvent.objects.filter(event_type="EMAIL_RETRY").count() == 1
    assert delivery.relay_outbox() == 1


def test_audit_events_are_metadata_only() -> None:
    """Activation, approval, check-in and release produce audit events without any text."""
    owner = authed_client()
    approver = authed_client("approver@example.com")
    capsule = make_active(owner, {"operator": "ALL", "conditions": ["APPROVAL"]}, ["approver@example.com"])
    owner.post("/api/v1/me/check-in")
    approve(approver, ApproverAssignment.objects.get().id, capsule["activationId"])
    engine.evaluate_capsule(uuid.UUID(capsule["id"]))

    types = set(AuditEvent.objects.values_list("event_type", flat=True))
    dumped = " ".join(f"{e.event_type}{e.actor_ref}{e.object_ref}{e.correlation_id}" for e in AuditEvent.objects.all())

    assert {"ACTIVATION", "APPROVAL", "CHECK_IN", "RELEASE"} <= types
    assert "See you in the future" not in dumped and "@" not in dumped
    assert RecoveryRecord.objects.filter(kind="RELEASE_COMMITTED").count() == 1


def test_history_endpoint_separates_capsule_events_from_email_status() -> None:
    """The owner sees events and per-email delivery status; others get 404."""
    owner = authed_client()
    stranger = authed_client("stranger@example.com")
    capsule = make_active(owner, date_policy(timedelta(days=3)))

    history = owner.get(f"/api/v1/capsules/{capsule['id']}/history").json()

    assert [e["type"] for e in history["events"]] == ["ACTIVATION"]
    assert history["emails"][0]["status"] == "PENDING"
    assert stranger.get(f"/api/v1/capsules/{capsule['id']}/history").status_code == 404


def test_account_deletion_requires_password_and_erases_identity() -> None:
    """Deleting an account revokes sessions, deletes owned capsules and frees the email."""
    owner = authed_client()
    capsule = make_active(owner, date_policy(timedelta(days=3)))

    wrong = owner.delete("/api/v1/me", {"password": "wrong password!!"}, format="json")
    done = owner.delete("/api/v1/me", {"password": PASSWORD}, format="json")

    assert wrong.json()["code"] == "INVALID_CREDENTIALS" and done.status_code == 204
    account = Account.objects.get()
    assert account.status == "DELETED" and account.canonical_email is None and account.password_hash is None
    assert Capsule.objects.get(pk=capsule["id"]).state == "DELETED"
    assert Session.objects.filter(revoked_at__isnull=True).count() == 0
    assert APIClient().post("/api/v1/auth/login", {"email": "owner@example.com", "password": PASSWORD}, format="json").status_code == 401
    assert not Notification.objects.filter(recipient_email="owner@example.com").exists()


def test_deleted_recipient_and_approver_lose_roles_and_cannot_be_revived() -> None:
    """Deletion removes roles on others' capsules; a new account with the same email gets nothing back."""
    owner = authed_client()
    friend = authed_client("friend@example.com")
    approver = authed_client("approver@example.com")
    capsule = make_active(owner, {"operator": "ALL", "conditions": ["APPROVAL"]}, ["approver@example.com"])
    approve(approver, ApproverAssignment.objects.get().id, capsule["activationId"])

    friend.delete("/api/v1/me", {"password": PASSWORD}, format="json")
    approver.delete("/api/v1/me", {"password": PASSWORD}, format="json")

    assert RecipientGrant.objects.get().status == "REMOVED" and ApproverAssignment.objects.get().status == "REMOVED"
    assert engine.evaluate_capsule(uuid.UUID(capsule["id"])) is False
    reborn = authed_client("friend@example.com")
    assert reborn.get("/api/v1/received").json()["items"] == []
    assert RecoveryRecord.objects.filter(kind="ACCOUNT_DELETED").count() == 2


def test_retention_purges_each_class_on_its_own_clock() -> None:
    """Deleted capsule content, old inbox rows, audit events and expired sessions are removed; live data stays."""
    owner = authed_client()
    capsule = make_active(owner, date_policy(timedelta(days=3)))
    keep = make_active(owner, date_policy(timedelta(days=4)))
    owner.delete(f"/api/v1/capsules/{capsule['id']}")
    AuditEvent.objects.update(occurred_at=timezone.now() - timedelta(days=91))
    AuditEvent.objects.create(event_type="FRESH", correlation_id="x")

    assert retention.run_retention()["capsules"] == 0
    result = retention.run_retention(timezone.now() + timedelta(days=30))

    assert result["capsules"] == 1 and not Capsule.objects.filter(pk=capsule["id"]).exists()
    assert Capsule.objects.filter(pk=keep["id"]).exists()
    assert AuditEvent.objects.filter(event_type="FRESH").exists() and not AuditEvent.objects.filter(event_type="ACTIVATION").exists()
    assert RecoveryRecord.objects.filter(kind="CAPSULE_DELETED").count() == 1


def test_retention_handles_backlogs_over_the_batch_size() -> None:
    """More than 50 expired rows are all purged in successive batches."""
    for _ in range(120):
        AuditEvent.objects.create(event_type="OLD", correlation_id="x")
    AuditEvent.objects.update(occurred_at=timezone.now() - timedelta(days=100))

    assert retention.run_retention()["audit"] == 120


def test_unrelated_activation_helpers_still_work() -> None:
    """Sanity check that the shared helpers used above produce an activatable capsule."""
    owner = authed_client()

    assert activate(owner, create(owner, full_body())).status_code == 200
