import uuid
from datetime import timedelta
from typing import Any

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from capsules import engine
from capsules.models import ApproverAssignment, Capsule, RecipientGrant, ReleaseCondition
from identity.models import AccountStatus
from notifications.models import Notification
from tests.factories import authed_client, login
from tests.test_capsules import activate, create, full_body
from tests.test_engine import date_policy, make_active

pytestmark = pytest.mark.django_db

SECRET = "the secret message text"


def release(capsule: dict[str, Any]) -> None:
    """Force a date-based capsule due and release it.

    :param capsule: The active capsule JSON.
    """
    ReleaseCondition.objects.filter(capsule_id=capsule["id"]).update(release_at=timezone.now() - timedelta(seconds=1))
    assert engine.evaluate_capsule(uuid.UUID(capsule["id"]))


def setup_released(recipients: list[str]) -> dict[str, Any]:
    """Create an owner, an active dated capsule for the recipients and release it.

    :param recipients: Recipient emails.
    :returns: The capsule JSON.
    """
    owner = authed_client()
    draft = create(owner, full_body(message=SECRET, title="Secret title", recipients=recipients, policy=date_policy(timedelta(hours=1))))
    capsule = activate(owner, draft).json()
    release(capsule)

    return capsule


def test_recipient_cannot_read_before_release_and_sees_no_preview() -> None:
    """A locked capsule gives 403 CAPSULE_LOCKED and the invitation list holds no text or title."""
    owner = authed_client()
    friend = authed_client("friend@example.com")
    activate(owner, create(owner, full_body(message=SECRET, title="Secret title")))
    capsule_id = Capsule.objects.get().id

    locked = friend.get(f"/api/v1/received/{capsule_id}/content")
    listing = friend.get("/api/v1/received")

    assert locked.status_code == 403 and locked.json()["code"] == "CAPSULE_LOCKED"
    assert SECRET not in locked.content.decode() and "Secret title" not in listing.content.decode()
    assert listing["Cache-Control"] == "private, no-store"
    assert locked["Cache-Control"] == "private, no-store"
    assert listing.json()["items"][0]["status"] == "LOCKED"


def test_recipient_reads_released_content_without_caching() -> None:
    """After release a designated verified recipient reads the text with no-store caching."""
    capsule = setup_released(["friend@example.com"])
    friend = authed_client("friend@example.com")

    response = friend.get(f"/api/v1/received/{capsule['id']}/content")

    assert response.status_code == 200 and response.json()["message"] == SECRET
    assert response["Cache-Control"] == "no-store"
    assert friend.get("/api/v1/received").json()["items"][0]["status"] == "AVAILABLE"


def test_unrelated_and_unverified_users_cannot_read() -> None:
    """Strangers get 404, unverified recipients 403, and the owner's id grants nothing."""
    capsule = setup_released(["friend@example.com"])
    stranger = authed_client("stranger@example.com")
    unverified = authed_client("friend@example.com", status=AccountStatus.UNVERIFIED)
    url = f"/api/v1/received/{capsule['id']}/content"

    assert stranger.get(url).status_code == 404
    assert unverified.get(url).json()["code"] == "EMAIL_NOT_VERIFIED"
    assert stranger.get(f"/api/v1/received/{uuid.uuid4()}/content").status_code == 404
    assert stranger.get("/api/v1/received/not-a-uuid/content").status_code == 400


def test_approver_who_is_not_recipient_has_no_read_access() -> None:
    """Approving never grants reading."""
    owner = authed_client()
    approver = authed_client("approver@example.com")
    draft = create(owner, full_body(message=SECRET, policy={"operator": "ALL", "conditions": ["APPROVAL"]}, approvers=["approver@example.com"]))
    capsule = activate(owner, draft).json()
    Capsule.objects.filter(pk=capsule["id"]).update(state="RELEASED")

    assert approver.get(f"/api/v1/received/{capsule['id']}/content").status_code == 404


def test_recipient_registering_after_release_can_read() -> None:
    """An invitee without an account reads after verifying the matching email."""
    capsule = setup_released(["late@example.com"])
    late = authed_client("late@example.com")

    assert late.get(f"/api/v1/received/{capsule['id']}/content").status_code == 200


def test_dismissal_blocks_only_that_recipient_and_suppresses_notices() -> None:
    """A dismissing recipient loses access and notices; others still read after release."""
    owner = authed_client()
    stay = authed_client("stay@example.com")
    leave = authed_client("leave@example.com")
    draft = create(owner, full_body(message=SECRET, recipients=["stay@example.com", "leave@example.com"], policy=date_policy(timedelta(hours=1))))
    capsule = activate(owner, draft).json()

    assert leave.post(f"/api/v1/received/{capsule['id']}/dismiss").status_code == 204
    assert leave.post(f"/api/v1/received/{capsule['id']}/dismiss").status_code == 204
    release(capsule)

    assert leave.get(f"/api/v1/received/{capsule['id']}/content").json()["code"] == "ACCESS_REMOVED"
    assert stay.get(f"/api/v1/received/{capsule['id']}/content").status_code == 200
    assert not Notification.objects.filter(recipient_email="leave@example.com", kind="CAPSULE_RELEASED").exists()
    assert leave.get("/api/v1/notifications").json()["items"] == []


def test_recipient_can_remove_access_after_release() -> None:
    """Removing own access after release blocks later reads."""
    capsule = setup_released(["friend@example.com"])
    friend = authed_client("friend@example.com")

    friend.post(f"/api/v1/received/{capsule['id']}/remove-access")

    assert friend.get(f"/api/v1/received/{capsule['id']}/content").json()["code"] == "ACCESS_REMOVED"


def test_owner_reinvitation_creates_a_new_grant() -> None:
    """An explicit recipient edit and reactivation replaces a dismissed grant with a new one."""
    owner = authed_client()
    capsule = make_active(owner, date_policy(timedelta(days=3)))
    capsule = owner.patch(f"/api/v1/capsules/{capsule['id']}", {"recipients": ["other@example.com"]}, format="json", HTTP_IF_MATCH=f'W/"capsule-{capsule["version"]}"').json()
    old_grant = RecipientGrant.objects.get(canonical_email="other@example.com")
    activate(owner, capsule)
    authed_client("other@example.com").post(f"/api/v1/received/{capsule['id']}/dismiss")
    current = owner.get(f"/api/v1/capsules/{capsule['id']}")

    edited = owner.patch(
        f"/api/v1/capsules/{capsule['id']}", {"recipients": ["other@example.com"]}, format="json", HTTP_IF_MATCH=current["ETag"]
    ).json()
    activate(owner, edited)

    new_grant = RecipientGrant.objects.get(canonical_email="other@example.com")
    assert new_grant.id != old_grant.id and new_grant.status == "INVITED"


def test_deleted_capsule_disappears_for_recipients() -> None:
    """Deleting a released capsule removes read access for recipients."""
    capsule = setup_released(["friend@example.com"])
    friend = authed_client("friend@example.com")
    owner = APIClient()
    owner.credentials(HTTP_AUTHORIZATION=f"Bearer {login(owner)}")

    owner.delete(f"/api/v1/capsules/{capsule['id']}")

    assert friend.get(f"/api/v1/received/{capsule['id']}/content").status_code == 404
    assert friend.get("/api/v1/received").json()["items"] == []


def test_approval_request_list_hides_content() -> None:
    """Approvers see current requests and whether they approved, without title or text."""
    owner = authed_client()
    approver = authed_client("approver@example.com")
    draft = create(owner, full_body(message=SECRET, title="Secret title", policy={"operator": "ALL", "conditions": ["APPROVAL"]}, approvers=["approver@example.com"]))
    activate(owner, draft)

    response = approver.get("/api/v1/approvals")
    item = response.json()["items"][0]
    approver.post(f"/api/v1/approvals/{item['approvalId']}", {"activationId": item["activationId"]}, format="json")

    assert SECRET not in response.content.decode() and "Secret title" not in response.content.decode()
    assert item["approved"] is False
    assert item["approverCount"] == 1
    assert item["policy"]["conditions"] == ["APPROVAL"]
    assert "approvers" not in item and "recipients" not in item
    assert approver.get("/api/v1/approvals").json()["items"][0]["approved"] is True
    assert ApproverAssignment.objects.count() == 1


def test_notifications_are_visible_only_to_the_matching_verified_account() -> None:
    """An invitee sees the invitation notice once, can mark it read, and others see nothing."""
    owner = authed_client()
    friend = authed_client("friend@example.com")
    stranger = authed_client("stranger@example.com")
    activate(owner, create(owner))

    listing = friend.get("/api/v1/notifications").json()["items"]
    notice_id = listing[0]["id"]
    friend.post(f"/api/v1/notifications/{notice_id}/read")

    assert [n["kind"] for n in listing] == ["INVITATION"] and listing[0]["read"] is False
    assert friend.get("/api/v1/notifications?unread=true").json()["items"] == []
    assert friend.get("/api/v1/notifications?unread=false").json()["items"][0]["read"] is True
    assert stranger.get("/api/v1/notifications").json()["items"] == []
    assert stranger.post(f"/api/v1/notifications/{notice_id}/read").status_code == 404


def test_received_deep_link_metadata_enforces_visibility_and_never_exposes_content() -> None:
    """Deep links share the list grant/state boundary, including after access removal."""
    owner = authed_client()
    friend = authed_client("friend@example.com")
    stranger = authed_client("stranger@example.com")
    draft = create(owner, full_body(message=SECRET, title="Secret title"))
    url = f"/api/v1/received/{draft['id']}"
    assert friend.get(url).status_code == 404
    capsule = activate(owner, draft).json()
    response = friend.get(url)
    assert response.status_code == 200
    assert response.json() == friend.get("/api/v1/received").json()["items"][0]
    assert response["Cache-Control"] == "no-store"
    assert SECRET not in response.content.decode() and "Secret title" not in response.content.decode()
    assert response.json()["status"] == "LOCKED"
    assert stranger.get(url).status_code == 404
    assert APIClient().get(url).status_code == 401
    assert friend.get("/api/v1/received/not-a-uuid").status_code == 400
    assert friend.get(f"/api/v1/received/{uuid.uuid4()}").status_code == 404
    owner.post(f"/api/v1/capsules/{capsule['id']}/pause")
    assert friend.get(url).status_code == 404
    current = owner.get(f"/api/v1/capsules/{capsule['id']}").json()
    capsule = activate(owner, current).json()
    release(capsule)
    assert friend.get(url).json()["status"] == "AVAILABLE"
    friend.post(f"/api/v1/received/{capsule['id']}/remove-access")
    assert friend.get(url).json()["status"] == "ACCESS_REMOVED"
    owner.delete(f"/api/v1/capsules/{capsule['id']}")
    assert friend.get(url).status_code == 404


def test_received_metadata_requires_verified_active_identity() -> None:
    """Neither an unverified invitee nor a suspended account gains metadata access."""
    owner = authed_client()
    unverified = authed_client("friend@example.com", status=AccountStatus.UNVERIFIED)
    capsule = activate(owner, create(owner)).json()
    url = f"/api/v1/received/{capsule['id']}"
    assert unverified.get(url).json()["code"] == "EMAIL_NOT_VERIFIED"
    from identity.models import Account

    Account.objects.filter(canonical_email="friend@example.com").update(status=AccountStatus.SUSPENDED)
    assert unverified.get(url).status_code == 401


def test_approval_policy_summary_omits_other_people_and_stale_activations() -> None:
    owner = authed_client()
    approver = authed_client("approver@example.com")
    stranger = authed_client("stranger@example.com")
    policy = {"operator": "ALL", "conditions": ["APPROVAL", "INACTIVITY"], "inactivityDays": 30}
    capsule = activate(owner, create(owner, full_body(message=SECRET, title="Secret title", policy=policy, approvers=["approver@example.com", "private@example.com"]))).json()
    response = approver.get("/api/v1/approvals")
    item = response.json()["items"][0]
    assert item["policy"]["inactivityDays"] == 30 and item["policy"]["operator"] == "ALL"
    assert item["approverCount"] == 2
    assert "private@example.com" not in response.content.decode()
    assert SECRET not in response.content.decode() and "Secret title" not in response.content.decode()
    assert stranger.get("/api/v1/approvals").json()["items"] == []
    assert APIClient().get("/api/v1/approvals").status_code == 401
    owner.post(f"/api/v1/capsules/{capsule['id']}/pause")
    assert approver.get("/api/v1/approvals").json()["items"] == []
    assert approver.post(f"/api/v1/approvals/{item['approvalId']}", {"activationId": item["activationId"]}, format="json").status_code == 409
