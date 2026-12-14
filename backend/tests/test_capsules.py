import uuid
from datetime import timedelta
from typing import Any

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from capsules.models import Activation, Capsule, CapsuleState
from identity.models import AccountStatus
from notifications.models import Notification
from tests.factories import authed_client

pytestmark = pytest.mark.django_db


def future(days: int = 30) -> str:
    """Return an ISO timestamp with explicit offset in the future.

    :param days: How many days ahead.
    :returns: The timestamp string.
    """
    return (timezone.now() + timedelta(days=days)).isoformat()


def full_body(**overrides: Any) -> dict[str, Any]:
    """Build a complete, activatable capsule write body.

    :param overrides: Fields to replace.
    :returns: The request body.
    """
    body: dict[str, Any] = {
        "title": "Hello",
        "message": "See you in the future",
        "recipients": ["friend@example.com"],
        "approvers": [],
        "policy": {"operator": "ALL", "conditions": ["DATE"], "releaseAt": future()},
    }
    body.update(overrides)

    return body


def create(client: APIClient, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """Create a draft and return its JSON.

    :param client: Authenticated client.
    :param body: Request body; defaults to a full body.
    :returns: The created capsule JSON.
    """
    response = client.post("/api/v1/capsules", body if body is not None else full_body(), format="json")
    assert response.status_code == 201, response.json()

    return response.json()


def activate(client: APIClient, capsule: dict[str, Any], **headers: str):
    """Call the activation endpoint with the capsule's current version.

    :param client: Authenticated client.
    :param capsule: Capsule JSON containing id and version.
    :param headers: Extra headers such as ``HTTP_IDEMPOTENCY_KEY``.
    :returns: The response.
    """
    return client.post(
        f"/api/v1/capsules/{capsule['id']}/activate", HTTP_IF_MATCH=f'W/"capsule-{capsule["version"]}"', **headers
    )


def test_create_draft_returns_etag_and_location() -> None:
    """A draft is created in state DRAFT with ETag and Location headers."""
    client = authed_client()

    response = client.post("/api/v1/capsules", full_body(), format="json")

    assert response.status_code == 201
    body = response.json()
    assert body["state"] == "DRAFT" and body["version"] == 1
    assert response["ETag"] == 'W/"capsule-1"'
    assert response["Location"] == f"/api/v1/capsules/{body['id']}"


def test_incomplete_draft_can_be_saved_but_not_activated() -> None:
    """An empty draft is accepted; activation reports the policy as incomplete."""
    client = authed_client()
    draft = create(client, {})

    response = activate(client, draft)

    assert draft["recipients"] == [] and draft["policy"]["conditions"] == []
    assert response.status_code == 422
    assert response.json()["code"] == "POLICY_INCOMPLETE"


def test_message_length_boundaries() -> None:
    """20,000 code points are accepted; 20,001 are rejected; multi-code-point characters count per code point."""
    client = authed_client()

    assert client.post("/api/v1/capsules", full_body(message="a" * 20000), format="json").status_code == 201
    too_long = client.post("/api/v1/capsules", full_body(message="a" * 20001), format="json")

    assert too_long.status_code == 422 and too_long.json()["code"] == "MESSAGE_TOO_LONG"
    emoji = client.post("/api/v1/capsules", full_body(message="\U0001F600" * 20000), format="json")
    assert emoji.status_code == 201


def test_whitespace_only_message_cannot_activate() -> None:
    """A whitespace-only message is rejected at activation."""
    client = authed_client()
    draft = create(client, full_body(message="   \n "))

    assert activate(client, draft).status_code == 422


def test_attachments_and_unknown_fields_are_rejected() -> None:
    """Files are outside the MVP, so an attachments field is a malformed request."""
    client = authed_client()

    response = client.post("/api/v1/capsules", full_body(attachments=["x"]), format="json")

    assert response.status_code == 400 and response.json()["code"] == "MALFORMED_REQUEST"


def test_unverified_account_cannot_create() -> None:
    """Unverified accounts get EMAIL_NOT_VERIFIED."""
    client = authed_client(status=AccountStatus.UNVERIFIED)

    response = client.post("/api/v1/capsules", full_body(), format="json")

    assert response.status_code == 403 and response.json()["code"] == "EMAIL_NOT_VERIFIED"


def test_recipient_and_approver_limits_ignore_duplicates() -> None:
    """Canonical duplicates collapse; more than ten distinct addresses are rejected."""
    client = authed_client()
    duplicates = ["A@example.com", " a@example.com"] + [f"r{i}@example.com" for i in range(9)]

    ok = client.post("/api/v1/capsules", full_body(recipients=duplicates), format="json")
    too_many = client.post(
        "/api/v1/capsules", full_body(recipients=[f"r{i}@example.com" for i in range(11)]), format="json"
    )

    assert ok.status_code == 201 and len(ok.json()["recipients"]) == 10
    assert too_many.status_code == 400


def test_owner_cannot_be_approver() -> None:
    """Listing the owner as approver is rejected."""
    client = authed_client()

    response = client.post("/api/v1/capsules", full_body(approvers=["Owner@example.com"]), format="json")

    assert response.status_code == 422 and response.json()["code"] == "OWNER_CANNOT_APPROVE"


def test_activation_creates_activation_and_invitations() -> None:
    """Activation moves the capsule to ACTIVE, records an activation and one invitation per recipient."""
    client = authed_client()
    draft = create(client, full_body(recipients=["a@example.com", "b@example.com"]))

    response = activate(client, draft)

    body = response.json()
    assert response.status_code == 200 and body["state"] == "ACTIVE" and body["activationId"]
    assert Notification.objects.filter(kind="INVITATION", channel="EMAIL").count() == 2
    assert Notification.objects.filter(kind="INVITATION", channel="IN_APP").count() == 2


@pytest.mark.parametrize(
    ("policy", "code"),
    [
        ({"operator": "ALL", "conditions": ["DATE"], "releaseAt": None}, "POLICY_INCOMPLETE"),
        ({"operator": "ALL", "conditions": []}, "POLICY_INCOMPLETE"),
        ({"operator": "ALL", "conditions": ["INACTIVITY"]}, "POLICY_INCOMPLETE"),
        ({"operator": None, "conditions": ["DATE", "INACTIVITY"], "inactivityDays": 3}, "POLICY_INCOMPLETE"),
        ({"operator": "ALL", "conditions": ["APPROVAL"]}, "POLICY_INCOMPLETE"),
    ],
)
def test_activation_rejects_incomplete_policies(policy: dict[str, Any], code: str) -> None:
    """Missing parameters, operator or approvers block activation with a specific code."""
    client = authed_client()
    if "releaseAt" not in policy and "DATE" in policy["conditions"]:
        policy["releaseAt"] = future()
    draft = create(client, full_body(policy=policy))

    response = activate(client, draft)

    assert response.status_code == 422 and response.json()["code"] == code


def test_activation_date_must_be_future_and_within_five_years() -> None:
    """Past dates and dates beyond five years fail with RELEASE_DATE_IN_PAST."""
    client = authed_client()

    for days in (-1, 365 * 5 + 5):
        draft = create(client, full_body(policy={"operator": "ALL", "conditions": ["DATE"], "releaseAt": future(days)}))
        response = activate(client, draft)
        assert response.json()["code"] == "RELEASE_DATE_IN_PAST"


def test_policy_validation_at_write_time() -> None:
    """Duplicate conditions, naive timestamps and out-of-range or non-integer intervals are rejected."""
    client = authed_client()
    bad_policies = [
        {"conditions": ["DATE", "DATE"]},
        {"conditions": ["DATE"], "releaseAt": "2030-01-01T00:00:00"},
        {"conditions": ["INACTIVITY"], "inactivityDays": 0},
        {"conditions": ["INACTIVITY"], "inactivityDays": 366},
        {"conditions": ["INACTIVITY"], "inactivityDays": 1.5},
        {"conditions": ["INACTIVITY"], "inactivityDays": True},
        {"conditions": ["DATE"], "nested": {"any": []}},
    ]

    for policy in bad_policies:
        response = client.post("/api/v1/capsules", full_body(policy=policy), format="json")
        assert response.status_code == 400, policy


def test_activation_requires_if_match_and_detects_stale_versions() -> None:
    """Missing If-Match gives 428; a stale one gives 412."""
    client = authed_client()
    draft = create(client)

    missing = client.post(f"/api/v1/capsules/{draft['id']}/activate")
    stale = client.post(f"/api/v1/capsules/{draft['id']}/activate", HTTP_IF_MATCH='W/"capsule-9"')

    assert missing.status_code == 428
    assert stale.status_code == 412 and stale.json()["code"] == "VERSION_MISMATCH"


def test_repeated_activation_with_same_key_is_replayed() -> None:
    """The same idempotency key returns the original result without a second activation or notices."""
    client = authed_client()
    draft = create(client)
    key = str(uuid.uuid4())

    first = activate(client, draft, HTTP_IDEMPOTENCY_KEY=key)
    second = activate(client, draft, HTTP_IDEMPOTENCY_KEY=key)

    assert first.status_code == second.status_code == 200
    assert second.json() == first.json()
    assert Activation.objects.count() == 1
    assert Notification.objects.filter(channel="EMAIL").count() == 1


def test_idempotency_key_reuse_with_different_payload_conflicts() -> None:
    """The same key with a different body is IDEMPOTENCY_KEY_REUSED."""
    client = authed_client()
    key = str(uuid.uuid4())
    client.post("/api/v1/capsules", full_body(), format="json", HTTP_IDEMPOTENCY_KEY=key)

    response = client.post("/api/v1/capsules", full_body(title="Other"), format="json", HTTP_IDEMPOTENCY_KEY=key)

    assert response.status_code == 409 and response.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert Capsule.objects.count() == 1


def test_activating_active_capsule_conflicts() -> None:
    """Activating an already active capsule gives CAPSULE_ALREADY_ACTIVE."""
    client = authed_client()
    active = activate(client, create(client)).json()

    response = activate(client, active)

    assert response.status_code == 409 and response.json()["code"] == "CAPSULE_ALREADY_ACTIVE"


def test_twenty_first_active_capsule_is_rejected() -> None:
    """Only 20 capsules can be ACTIVE; paused and draft ones do not count."""
    client = authed_client()
    for _ in range(20):
        assert activate(client, create(client)).status_code == 200
    extra = create(client)

    response = activate(client, extra)

    assert response.status_code == 409 and response.json()["code"] == "ACTIVE_CAPSULE_LIMIT"
    paused = client.post(f"/api/v1/capsules/{Capsule.objects.filter(state='ACTIVE').first().id}/pause")
    assert paused.status_code == 200
    assert activate(client, extra).status_code == 200


def test_editing_active_capsule_pauses_it_and_invalidates_activation() -> None:
    """Editing an active capsule atomically pauses it; reactivation creates a new activation."""
    client = authed_client()
    active = activate(client, create(client)).json()

    edited = client.patch(
        f"/api/v1/capsules/{active['id']}",
        '{"message": "changed"}',
        content_type="application/merge-patch+json",
        HTTP_IF_MATCH=f'W/"capsule-{active["version"]}"',
    )

    body = edited.json()
    assert edited.status_code == 200 and body["state"] == "PAUSED" and body["activationId"] is None
    again = activate(client, body).json()
    assert again["activationId"] != active["activationId"]
    assert Activation.objects.filter(invalidated_at__isnull=False).count() == 1


def test_patch_requires_if_match_and_merges_policy() -> None:
    """PATCH without If-Match is 428; a policy merge keeps unmentioned values."""
    client = authed_client()
    draft = create(client)
    url = f"/api/v1/capsules/{draft['id']}"

    missing = client.patch(url, {"title": "x"}, format="json")
    merged = client.patch(url, {"policy": {"operator": "ANY"}}, format="json", HTTP_IF_MATCH='W/"capsule-1"')

    assert missing.status_code == 428
    assert merged.json()["policy"]["conditions"] == ["DATE"] and merged.json()["policy"]["operator"] == "ANY"
    assert merged.json()["version"] == 2


def test_released_capsule_is_immutable() -> None:
    """Edit, pause and activate fail with CAPSULE_ALREADY_RELEASED once released."""
    client = authed_client()
    capsule = create(client)
    Capsule.objects.filter(pk=capsule["id"]).update(state=CapsuleState.RELEASED)
    url = f"/api/v1/capsules/{capsule['id']}"

    edit = client.patch(url, {"title": "x"}, format="json", HTTP_IF_MATCH='W/"capsule-1"')

    assert edit.json()["code"] == "CAPSULE_ALREADY_RELEASED"
    assert client.post(f"{url}/pause").json()["code"] == "CAPSULE_ALREADY_RELEASED"
    assert activate(client, capsule).json()["code"] == "CAPSULE_ALREADY_RELEASED"


def test_pause_requires_active_state() -> None:
    """Pausing a draft is CAPSULE_NOT_ACTIVE."""
    client = authed_client()
    draft = create(client)

    response = client.post(f"/api/v1/capsules/{draft['id']}/pause")

    assert response.status_code == 409 and response.json()["code"] == "CAPSULE_NOT_ACTIVE"


def test_delete_hides_capsule_and_is_repeatable() -> None:
    """Deleted capsules disappear from reads; repeating the delete is a 204; pending notices are suppressed."""
    client = authed_client()
    active = activate(client, create(client)).json()
    url = f"/api/v1/capsules/{active['id']}"

    assert client.delete(url).status_code == 204
    assert client.delete(url).status_code == 204

    assert client.get(url).status_code == 404
    assert client.get("/api/v1/capsules").json()["items"] == []
    assert Capsule.objects.get().purge_due_at is not None
    assert not Notification.objects.filter(status="PENDING").exists()


def test_capsules_are_private_to_their_owner() -> None:
    """Another account gets 404 for read, edit, activate, pause and delete."""
    owner = authed_client("owner@example.com")
    stranger = authed_client("stranger@example.com")
    draft = create(owner)
    url = f"/api/v1/capsules/{draft['id']}"

    assert stranger.get(url).status_code == 404
    assert stranger.patch(url, {"title": "x"}, format="json", HTTP_IF_MATCH='W/"capsule-1"').status_code == 404
    assert stranger.post(f"{url}/pause").status_code == 404
    assert stranger.delete(url).status_code == 404
    assert stranger.get("/api/v1/capsules").json()["items"] == []


def test_list_filters_by_state_and_paginates() -> None:
    """The list supports a state filter and cursor pagination."""
    client = authed_client()
    for _ in range(3):
        create(client)
    activate(client, create(client))

    first = client.get("/api/v1/capsules?limit=2").json()
    second = client.get(f"/api/v1/capsules?limit=2&cursor={first['nextCursor']}").json()
    drafts = client.get("/api/v1/capsules?state=DRAFT").json()

    assert len(first["items"]) == 2 and len(second["items"]) == 2 and second["nextCursor"] is None
    assert len(drafts["items"]) == 3
    assert client.get("/api/v1/capsules?limit=0").status_code == 400
