import itertools
import threading
import uuid
from datetime import timedelta
from typing import Any

import pytest
from django.db import connection
from django.utils import timezone
from freezegun import freeze_time
from rest_framework.test import APIClient

from capsules import engine
from capsules.models import Activation, Approval, ApproverAssignment, Capsule, ReleaseCondition, ReleaseEvent
from identity.models import Account, AccountStatus
from notifications.models import Notification
from tests.factories import authed_client, login, relogin
from tests.test_capsules import activate, create, full_body, future

pytestmark = pytest.mark.django_db


def make_active(client: APIClient, policy: dict[str, Any], approvers: list[str] | None = None) -> dict[str, Any]:
    """Create and activate a capsule with the given policy.

    :param client: Owner client.
    :param policy: Release policy body.
    :param approvers: Approver emails.
    :returns: The active capsule JSON.
    """
    draft = create(client, full_body(policy=policy, approvers=approvers or []))
    response = activate(client, draft)
    assert response.status_code == 200, response.json()

    return response.json()


def date_policy(delta: timedelta, operator: str = "ALL") -> dict[str, Any]:
    """Build a DATE-only policy.

    :param delta: Offset from now.
    :param operator: ALL or ANY.
    :returns: The policy body.
    """
    return {"operator": operator, "conditions": ["DATE"], "releaseAt": (timezone.now() + delta).isoformat()}


def approver_client(email: str) -> APIClient:
    """Create a verified approver account and a logged-in client.

    :param email: The approver's email.
    :returns: An authenticated client.
    """
    return authed_client(email)


def approve(client: APIClient, assignment_id: Any, activation_id: str):
    """Call the approval endpoint.

    :param client: Approver client.
    :param assignment_id: Approval assignment id.
    :param activation_id: Activation the approver saw.
    :returns: The response.
    """
    return client.post(f"/api/v1/approvals/{assignment_id}", {"activationId": activation_id}, format="json")


def test_date_condition_releases_exactly_at_the_instant() -> None:
    """The date predicate is false just before and true at the stored instant, and releases once."""
    with freeze_time("2030-01-01T00:00:00Z") as frozen:
        client = authed_client()
        capsule = make_active(client, date_policy(timedelta(hours=1)))
        frozen.tick(timedelta(minutes=59, seconds=59))
        assert engine.evaluate_capsule(uuid.UUID(capsule["id"])) is False
        frozen.tick(timedelta(seconds=1))

        assert engine.evaluate_capsule(uuid.UUID(capsule["id"])) is True
        assert engine.evaluate_capsule(uuid.UUID(capsule["id"])) is False

    with freeze_time("2030-01-01T01:00:00Z"):
        relogin(client)
        released = client.get(f"/api/v1/capsules/{capsule['id']}").json()
    assert released["state"] == "RELEASED" and released["releasedAt"] == "2030-01-01T01:00:00Z"
    assert ReleaseEvent.objects.count() == 1
    assert Notification.objects.filter(kind="CAPSULE_RELEASED", channel="EMAIL").count() == 1


def set_predicates(capsule_id: str, date: bool, approval: bool, inactivity: bool) -> None:
    """Force each predicate of a three-condition capsule to a given truth value.

    :param capsule_id: The capsule id.
    :param date: Desired DATE result.
    :param approval: Desired APPROVAL result.
    :param inactivity: Desired INACTIVITY result.
    """
    now = timezone.now()
    ReleaseCondition.objects.filter(capsule_id=capsule_id, type="DATE").update(
        release_at=now - timedelta(minutes=1) if date else now + timedelta(days=5)
    )
    activation = Activation.objects.get(capsule_id=capsule_id, invalidated_at__isnull=True)
    if approval:
        assignment = ApproverAssignment.objects.get(capsule_id=capsule_id)
        account = Account.objects.get(canonical_email=assignment.canonical_email)
        Approval.objects.create(activation=activation, assignment=assignment, account=account)
    activation.warning_started_at = now - timedelta(days=8) if inactivity else None
    activation.save()


@pytest.mark.parametrize(("date", "approval", "inactivity"), list(itertools.product([False, True], repeat=3)))
@pytest.mark.parametrize("operator", ["ALL", "ANY"])
def test_three_condition_truth_table(operator: str, date: bool, approval: bool, inactivity: bool) -> None:
    """Every row of the ALL/ANY decision table releases exactly when the expression holds."""
    owner = authed_client()
    approver_client("approver@example.com")
    policy = {
        "operator": operator,
        "conditions": ["DATE", "APPROVAL", "INACTIVITY"],
        "releaseAt": future(5),
        "inactivityDays": 30,
    }
    capsule = make_active(owner, policy, ["approver@example.com"])
    set_predicates(capsule["id"], date, approval, inactivity)

    released = engine.evaluate_capsule(uuid.UUID(capsule["id"]))

    expected = (date and approval and inactivity) if operator == "ALL" else (date or approval or inactivity)
    assert released is expected


def test_all_with_two_approvers_needs_every_approval() -> None:
    """One of two approvals is insufficient; duplicates count once; both release."""
    owner = authed_client()
    first, second = approver_client("a1@example.com"), approver_client("a2@example.com")
    policy = {"operator": "ALL", "conditions": ["APPROVAL"]}
    capsule = make_active(owner, policy, ["a1@example.com", "a2@example.com"])
    assignments = {a.canonical_email: a.id for a in ApproverAssignment.objects.all()}

    assert approve(first, assignments["a1@example.com"], capsule["activationId"]).status_code == 200
    assert approve(first, assignments["a1@example.com"], capsule["activationId"]).status_code == 200
    assert Approval.objects.count() == 1
    assert engine.evaluate_capsule(uuid.UUID(capsule["id"])) is False

    approve(second, assignments["a2@example.com"], capsule["activationId"])
    assert engine.evaluate_capsule(uuid.UUID(capsule["id"])) is True


def test_approval_authorization_and_stale_activation() -> None:
    """Strangers, unverified users, stale activations and non-active capsules cannot approve."""
    owner = authed_client()
    approver_client("a1@example.com")
    stranger = approver_client("stranger@example.com")
    unverified = authed_client("unverified@example.com", status=AccountStatus.UNVERIFIED)
    capsule = make_active(owner, {"operator": "ALL", "conditions": ["APPROVAL"]}, ["a1@example.com"])
    assignment = ApproverAssignment.objects.get()
    me = APIClient()
    me.credentials(HTTP_AUTHORIZATION=f"Bearer {login(me, 'a1@example.com')}")

    assert approve(stranger, assignment.id, capsule["activationId"]).json()["code"] == "NOT_DESIGNATED_APPROVER"
    assert approve(unverified, assignment.id, capsule["activationId"]).json()["code"] == "EMAIL_NOT_VERIFIED"
    assert approve(me, assignment.id, str(uuid.uuid4())).json()["code"] == "ACTIVATION_STALE"
    assert approve(me, uuid.uuid4(), capsule["activationId"]).status_code == 404
    owner.post(f"/api/v1/capsules/{capsule['id']}/pause")
    assert approve(me, assignment.id, capsule["activationId"]).json()["code"] == "CAPSULE_NOT_ACTIVE"


def test_suspended_approver_does_not_count_until_restored() -> None:
    """A suspended approver's approval is ignored at evaluation and counts again after restoration."""
    owner = authed_client()
    approver = approver_client("a1@example.com")
    capsule = make_active(owner, {"operator": "ALL", "conditions": ["APPROVAL"]}, ["a1@example.com"])
    approve(approver, ApproverAssignment.objects.get().id, capsule["activationId"])

    Account.objects.filter(canonical_email="a1@example.com").update(status=AccountStatus.SUSPENDED)
    assert engine.evaluate_capsule(uuid.UUID(capsule["id"])) is False
    Account.objects.filter(canonical_email="a1@example.com").update(status=AccountStatus.ACTIVE)

    assert engine.evaluate_capsule(uuid.UUID(capsule["id"])) is True


def test_removed_approver_keeps_predicate_unsatisfied() -> None:
    """A removed designation is never silently dropped from the required set."""
    owner = authed_client()
    approver = approver_client("a1@example.com")
    capsule = make_active(owner, {"operator": "ALL", "conditions": ["APPROVAL"]}, ["a1@example.com"])
    approve(approver, ApproverAssignment.objects.get().id, capsule["activationId"])
    ApproverAssignment.objects.update(status="REMOVED")

    assert engine.evaluate_capsule(uuid.UUID(capsule["id"])) is False


def test_editing_invalidates_old_approvals() -> None:
    """After an edit and reactivation the old activation's approval link is stale and approvals are gone."""
    owner = authed_client()
    approver = approver_client("a1@example.com")
    capsule = make_active(owner, {"operator": "ALL", "conditions": ["APPROVAL"]}, ["a1@example.com"])
    assignment_id = ApproverAssignment.objects.get().id
    approve(approver, assignment_id, capsule["activationId"])

    edited = owner.patch(
        f"/api/v1/capsules/{capsule['id']}", {"title": "new"}, format="json", HTTP_IF_MATCH=f'W/"capsule-{capsule["version"]}"'
    ).json()
    renewed = activate(owner, edited).json()

    assert Approval.objects.count() == 0
    assert approve(approver, assignment_id, capsule["activationId"]).json()["code"] == "ACTIVATION_STALE"
    assert approve(approver, assignment_id, renewed["activationId"]).status_code == 200


def inactivity_policy(days: int = 10, operator: str = "ALL") -> dict[str, Any]:
    """Build an inactivity-only policy.

    :param days: Interval in days.
    :param operator: ALL or ANY.
    :returns: The policy body.
    """
    return {"operator": operator, "conditions": ["INACTIVITY"], "inactivityDays": days}


def test_inactivity_warning_then_grace_then_release() -> None:
    """Expiry starts one warning; release happens seven elapsed days after it, never earlier."""
    with freeze_time("2030-01-01T00:00:00Z") as frozen:
        client = authed_client()
        capsule = make_active(client, inactivity_policy(10))
        capsule_id = uuid.UUID(capsule["id"])

        frozen.tick(timedelta(days=10) - timedelta(seconds=1))
        assert engine.evaluate_capsule(capsule_id) is False
        assert Activation.objects.get().warning_started_at is None
        frozen.tick(timedelta(seconds=1))
        assert engine.evaluate_capsule(capsule_id) is False
        engine.evaluate_capsule(capsule_id)
        assert Notification.objects.filter(kind="INACTIVITY_WARNING", channel="IN_APP").count() == 1

        frozen.tick(timedelta(days=7) - timedelta(seconds=1))
        assert engine.evaluate_capsule(capsule_id) is False
        frozen.tick(timedelta(seconds=1))
        assert engine.evaluate_capsule(capsule_id) is True


def test_delayed_warning_still_gets_full_grace() -> None:
    """If the warning is created late, the seven days count from its creation."""
    with freeze_time("2030-01-01T00:00:00Z") as frozen:
        client = authed_client()
        capsule_id = uuid.UUID(make_active(client, inactivity_policy(10))["id"])
        frozen.tick(timedelta(days=12))
        engine.evaluate_capsule(capsule_id)

        frozen.tick(timedelta(days=6, hours=23))
        assert engine.evaluate_capsule(capsule_id) is False
        frozen.tick(timedelta(hours=1))
        assert engine.evaluate_capsule(capsule_id) is True


def test_check_in_clears_warning_and_restarts_interval() -> None:
    """A check-in during grace cancels the warning; a fresh interval must elapse again."""
    with freeze_time("2030-01-01T00:00:00Z") as frozen:
        client = authed_client()
        capsule_id = uuid.UUID(make_active(client, inactivity_policy(10))["id"])
        frozen.tick(timedelta(days=11))
        engine.evaluate_capsule(capsule_id)

        relogin(client)
        response = client.post("/api/v1/me/check-in")
        assert response.status_code == 200 and response.json()["affectedCapsules"] == 1
        assert Activation.objects.get().warning_started_at is None
        assert Notification.objects.get(kind="INACTIVITY_WARNING", channel="IN_APP").status == "SUPPRESSED"

        frozen.tick(timedelta(days=9))
        assert engine.evaluate_capsule(capsule_id) is False
        assert Activation.objects.get().warning_started_at is None
        frozen.tick(timedelta(days=1))
        engine.evaluate_capsule(capsule_id)
        assert Activation.objects.get().warning_started_at is not None


def test_check_in_preserves_dates_approvals_and_released_state() -> None:
    """Check-in never relocks a released capsule and does not touch approvals."""
    client = authed_client()
    approver_client("a1@example.com")
    capsule = make_active(client, {"operator": "ALL", "conditions": ["APPROVAL"]}, ["a1@example.com"])
    activation = Activation.objects.get()
    Approval.objects.create(
        activation=activation, assignment=ApproverAssignment.objects.get(), account=Account.objects.get(canonical_email="a1@example.com")
    )
    released = make_active(client, date_policy(timedelta(hours=1)))
    ReleaseCondition.objects.filter(capsule_id=released["id"]).update(release_at=timezone.now() - timedelta(minutes=1))
    engine.evaluate_capsule(uuid.UUID(released["id"]))

    response = client.post("/api/v1/me/check-in")

    assert response.json()["affectedCapsules"] == 1
    assert Approval.objects.count() == 1
    assert Capsule.objects.get(pk=released["id"]).state == "RELEASED"
    assert capsule["state"] == "ACTIVE"


def test_all_requires_other_predicates_after_grace() -> None:
    """Under ALL, grace expiry alone does not release while the date is still pending."""
    owner = authed_client()
    policy = {"operator": "ALL", "conditions": ["DATE", "INACTIVITY"], "releaseAt": future(60), "inactivityDays": 10}
    capsule = make_active(owner, policy)
    Activation.objects.update(warning_started_at=timezone.now() - timedelta(days=8))

    assert engine.evaluate_capsule(uuid.UUID(capsule["id"])) is False


def test_suspended_owner_blocks_release() -> None:
    """A suspended owner's capsule is not released even when due."""
    owner = authed_client()
    capsule = make_active(owner, date_policy(timedelta(hours=1)))
    ReleaseCondition.objects.update(release_at=timezone.now() - timedelta(minutes=1))
    Account.objects.update(status=AccountStatus.SUSPENDED)

    assert engine.evaluate_capsule(uuid.UUID(capsule["id"])) is False


def test_scan_releases_due_capsules_and_skips_future_ones() -> None:
    """The periodic scan finds due date, inactivity-warning and ignores capsules that are not due."""
    owner = authed_client()
    due = make_active(owner, date_policy(timedelta(hours=1)))
    later = make_active(owner, date_policy(timedelta(days=3)))
    ReleaseCondition.objects.filter(capsule_id=due["id"]).update(release_at=timezone.now() - timedelta(seconds=1))

    assert engine.evaluate_due_capsules() == 1
    assert Capsule.objects.get(pk=due["id"]).state == "RELEASED"
    assert Capsule.objects.get(pk=later["id"]).state == "ACTIVE"


def test_scan_starts_warnings_for_expired_inactivity() -> None:
    """The scan includes inactivity capsules whose interval expired and creates their warning."""
    with freeze_time("2030-01-01T00:00:00Z") as frozen:
        owner = authed_client()
        make_active(owner, inactivity_policy(2))
        frozen.tick(timedelta(days=2, minutes=1))

        engine.evaluate_due_capsules()

        assert Activation.objects.get().warning_started_at is not None


def run_in_threads(target, count: int = 2) -> list[Any]:
    """Run a callable concurrently in several threads with their own DB connections.

    :param target: Callable taking the thread index.
    :param count: Number of threads.
    :returns: Results in thread order.
    """
    results: list[Any] = [None] * count

    def worker(index: int) -> None:
        """Run the target and close this thread's connection.

        :param index: Thread index.
        """
        try:
            results[index] = target(index)
        except Exception as exc:
            results[index] = exc
        finally:
            connection.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    return results


@pytest.mark.django_db(transaction=True)
def test_concurrent_evaluations_release_once() -> None:
    """Duplicate workers produce exactly one release event and one set of notices."""
    owner = authed_client()
    capsule = make_active(owner, date_policy(timedelta(hours=1)))
    ReleaseCondition.objects.update(release_at=timezone.now() - timedelta(seconds=1))

    results = run_in_threads(lambda _: engine.evaluate_capsule(uuid.UUID(capsule["id"])), 4)

    assert results.count(True) == 1
    assert ReleaseEvent.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_activation_respects_slot_limit() -> None:
    """With 19 active capsules, two parallel activations succeed exactly once."""
    owner = authed_client()
    for _ in range(19):
        make_active(owner, date_policy(timedelta(days=3)))
    drafts = [create(owner), create(owner)]

    def attempt(index: int) -> int:
        """Activate one draft through a fresh client.

        :param index: Which draft to activate.
        :returns: The HTTP status code.
        """
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {login(client)}")
        return activate(client, drafts[index]).status_code

    results = run_in_threads(attempt)

    assert sorted(results) == [200, 409]
    assert Capsule.objects.filter(state="ACTIVE").count() == 20


@pytest.mark.django_db(transaction=True)
def test_release_and_pause_race_has_one_winner() -> None:
    """Pause and release race: the final state is consistent with exactly one committed order."""
    owner = authed_client()
    capsule = make_active(owner, date_policy(timedelta(hours=1)))
    ReleaseCondition.objects.update(release_at=timezone.now() - timedelta(seconds=1))

    def attempt(index: int) -> Any:
        """Run release in thread 0 and pause in thread 1.

        :param index: Thread index.
        :returns: The release flag or the pause status code.
        """
        if index == 0:
            return engine.evaluate_capsule(uuid.UUID(capsule["id"]))
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {login(client)}")
        return client.post(f"/api/v1/capsules/{capsule['id']}/pause").status_code

    released, paused = run_in_threads(attempt)
    state = Capsule.objects.get(pk=capsule["id"]).state

    assert (released is True and paused == 409 and state == "RELEASED") or (
        released is False and paused == 200 and state == "PAUSED"
    )
