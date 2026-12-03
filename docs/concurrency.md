# Dead Drop: Concurrency and Distributed Patterns

Dead Drop's planned deployment runs several API processes and several Celery workers against one PostgreSQL database. Redis work requests may be lost, repeated or reordered; PostgreSQL recovery scans make pending work recoverable. Users act from multiple tabs and devices. This document lists the seven flows where concurrency matters, shows each one as a sequence diagram, and explains which pattern provides the required outcome from [SRS §4.5](srs.md#45-evaluation-concurrency-and-release) and [§9.2](srs.md#92-lifecycle-transition-and-race-tables). These flows are design examples, not runtime verification.

## Shared rules

* **PostgreSQL is the single source of truth.** Redis messages contain only identifiers. Any task may be lost, repeated, or reordered without corrupting state.
* **Fixed lock order: accounts → capsules → activations/dependent rows.** Lock affected accounts in UUID order (including an acting approver, or all required approvers for an approval-based release), then affected capsules in UUID order, then activation/dependent rows with `SELECT … FOR UPDATE`. Discover accounts before locking and revalidate participant membership under the locks; retry if the set changed. This avoids lock-order deadlocks between cooperating paths; transactions aborted by PostgreSQL must still be retried safely.
* **Recheck after lock.** Eligibility read outside a lock is only a hint. The decision is recomputed after the locks are held.
* **Side effects after commit.** Domain changes and logical notifications commit together. EMAIL [Notification](data-model.md#31-operational-entity-dictionary) rows are the outbox. `transaction.on_commit` dispatches a wake-up task; recovery scans cover lost dispatch. SMTP I/O happens outside database transactions after a durable claim.

## Flow 1. Release vs account-wide check-in

**Context.** A capsule with `DATE OR INACTIVITY` (or `INACTIVITY` alone) is evaluated by a worker exactly when the owner presses "I'm alive". Both transactions read the same owner baseline. SRS §9.2 requires the outcome to follow the commit order: a committed check-in forces reevaluation, while a committed release stays permanent.

```mermaid
sequenceDiagram
    autonumber
    participant W as Worker (evaluate)
    actor O as Owner
    participant API as Django API
    participant DB as PostgreSQL

    par worker evaluates
        W->>DB: BEGIN
        W->>DB: SELECT account FOR UPDATE
        Note right of DB: Lock on account acquired by W
    and owner checks in
        O->>API: POST /me/check-in
        API->>DB: BEGIN
        API->>DB: SELECT account FOR UPDATE
        Note right of DB: API blocks, waiting for W
    end
    W->>DB: SELECT capsule FOR UPDATE
    W->>W: Recheck: inactivity + grace elapsed, state ACTIVE
    W->>DB: UPDATE capsule SET state = RELEASED, INSERT release_event
    W->>DB: COMMIT (locks released)
    DB-->>API: Lock granted
    API->>DB: UPDATE account.last_check_in_at = now()
    API->>DB: Reset baseline only for ACTIVE capsules (released one is skipped)
    API->>DB: COMMIT
    API-->>O: 200 {affectedCapsules: n}
    Note over W,API: Reverse order: check-in commits first, W then waits, rechecks and sees inactivity false, and only releases if another ANY predicate is true
```

**Pattern: pessimistic locking with a fixed lock order and recheck-after-lock.** Both transactions serialize on the account row, so they can never act on an inconsistent owner state. The worker recomputes eligibility after obtaining the locks, which makes the result follow the commit order exactly as specified. The same discipline covers release vs pause, edit, deletion, and suspension: each of them locks account → capsule and checks `state = ACTIVE` before changing anything.

**Requirements:** REQ-FUNC-019, REQ-FUNC-021, REQ-FUNC-027; scenario SC-11.

## Flow 2. Duplicate release tasks (at-least-once delivery)

**Context.** Beat requests a scan every 30 seconds. A slow scan can overlap with the next one, a worker can crash after commit but before acknowledging the task, and Redis can redeliver it. Two workers may therefore try to release the same capsule.

```mermaid
sequenceDiagram
    autonumber
    participant R as Redis
    participant W1 as Worker 1
    participant W2 as Worker 2
    participant DB as PostgreSQL

    R->>W1: release_capsule(id=42)
    R->>W2: release_capsule(id=42) (redelivered / overlapping scan)
    W1->>DB: BEGIN, lock affected accounts in order, then capsule 42
    W2->>DB: BEGIN, lock affected accounts in order (waits)
    W1->>DB: state ACTIVE and eligible, so set RELEASED
    W1->>DB: INSERT release_event(capsule_id=42) UNIQUE
    W1->>DB: INSERT notifications(event_id, recipient, channel) UNIQUE
    W1->>DB: COMMIT
    W1->>R: ack
    DB-->>W2: lock granted
    W2->>DB: SELECT capsule 42, state = RELEASED
    W2->>DB: ROLLBACK (no-op)
    W2->>R: ack
    Note over W2,DB: Even without the state guard, the UNIQUE constraint on release_event would reject a second release
```

**Pattern: idempotent consumer + recoverable delivery.** Tasks are allowed to repeat, so the handler is idempotent. A state guard (`state = ACTIVE`) and a unique `release_event.capsule_id` constraint guarantee one logical release. Unique `(event_id, recipient, channel)` keys guarantee one logical notification. `acks_late=True` defers acknowledgement, but some worker-loss cases are acknowledged even with that option; see the [Celery task documentation](https://docs.celeryq.dev/en/stable/userguide/tasks.html). PostgreSQL recovery scans cover work that is not redelivered. Replaying an old task after notification expiry does not recreate notices for an already released capsule.

**Requirements:** REQ-FUNC-021, REQ-REL-002; scenarios SC-11, SC-17.

## Flow 3. Concurrent and stale approvals

**Context.** An approver double-clicks "Approve" or opens the link on two devices. Meanwhile the owner may edit the capsule, which invalidates the activation. An old link from activation A1 must not authorize activation A2.

```mermaid
sequenceDiagram
    autonumber
    actor A as Approver (tab 1)
    actor A2 as Approver (tab 2)
    participant API as Django API
    participant DB as PostgreSQL
    participant R as Redis

    par
        A->>API: POST /approvals/{id} {activationId: A1}
    and
        A2->>API: POST /approvals/{id} {activationId: A1}
    end
    API->>DB: BEGIN, lock owner and approver accounts in UUID order, then capsule FOR UPDATE
    API->>DB: Recheck both accounts active and approver verified/designated
    API->>DB: Check current activation == A1 and state ACTIVE
    API->>DB: INSERT approval(activation_id, assignment_id, account_id) ON CONFLICT DO NOTHING
    API->>DB: COMMIT
    API-->>A: 200 approval
    API-->>A2: 200 approval (same row, no extra weight)
    API->>R: on_commit: evaluate_capsule(id)

    Note over A,DB: Later, the owner edits the capsule and reactivates it as A2
    A->>API: POST /approvals/{id} {activationId: A1} (old email link)
    API->>DB: current activation = A2, not A1
    API-->>A: 409 ACTIVATION_STALE
```

**Pattern: unique constraints + activation identities.** `UNIQUE(activation_id, assignment_id)` and `UNIQUE(activation_id, account_id)` make repeated approval converge on one logical row. Ordered account/capsule locks serialize approval against account suspension/deletion, edits and pause; a unique insert alone would not establish current eligibility. Edit or pause invalidates the activation; reactivation allocates a new identity, so stale links are rejected.

**Requirements:** REQ-FUNC-016, REQ-FUNC-012; scenario SC-09.

## Flow 4. Notifications: transactional outbox and retry

**Context.** A release must atomically make content readable **and** schedule notices. If the email were sent inside the transaction, a rollback would leave a sent email for an unreleased capsule. If it were sent after commit directly, a crash would lose it.

```mermaid
sequenceDiagram
    autonumber
    participant W as Worker (release)
    participant DB as PostgreSQL
    participant R as Redis
    participant RW as Worker (relay)
    participant S as SMTP

    W->>DB: BEGIN
    W->>DB: UPDATE capsule SET state = RELEASED
    W->>DB: INSERT notifications(event_id, recipient, channel, status)
    W->>DB: COMMIT
    W->>R: on_commit: relay_outbox
    Note over R: If Redis loses the task, the Beat recovery scan finds PENDING rows
    R->>RW: relay_outbox
    RW->>DB: BEGIN, claim up to 50 due EMAIL rows FOR UPDATE SKIP LOCKED
    RW->>DB: Recheck applicability and budget, reserve attempt and claim token with expiry
    RW->>DB: COMMIT
    RW->>DB: Recheck applicability immediately before send
    RW->>S: SEND generic notice
    alt SMTP accepted
        RW->>DB: Short transaction, verify claim token, status = ACCEPTED, completed_at = now()
    else temporary failure with budget remaining
        RW->>DB: Short transaction, verify claim token, schedule next fixed retry slot
    else permanent failure or cycle exhausted
        RW->>DB: Short transaction, verify claim token, status = FAILED, completed_at = now()
    end
    Note over RW,S: Timeout or expired claim consumes a reserved attempt and may duplicate transport, never logical release
```

**Pattern: transactional outbox + polling publisher + bounded retry.** Domain state and pending notifications commit together. A short `FOR UPDATE SKIP LOCKED` claim transaction reserves an attempt; SMTP runs after commit, and a claim-token check protects the result update. Expired claims are recovered from PostgreSQL. Reserve at most five attempts per cycle: initially, then approximately 5 minutes, 30 minutes, 2 hours and 24 hours from the first attempt, as required by REQ-FUNC-025. Recovery does not burst all missed slots or exceed the budget. A permanent rejection may fail immediately; an audited administrator retry starts a new bounded cycle under the same lock. An ambiguous timeout may duplicate email, and an already-started send cannot be recalled after deletion. Email status never changes release status; ACCEPTED proves SMTP acceptance only.

**Requirements:** REQ-FUNC-024, REQ-FUNC-025, REQ-REL-002; scenario SC-13.

## Flow 5. Concurrent edits from two tabs

**Context.** The owner edits a draft in a laptop tab and a phone tab. Without control, the last save silently overwrites the other one (lost update).

```mermaid
sequenceDiagram
    autonumber
    actor T1 as Tab 1
    actor T2 as Tab 2
    participant API as Django API
    participant DB as PostgreSQL

    T1->>API: GET /capsules/7
    API-->>T1: 200, ETag W/"capsule-3"
    T2->>API: GET /capsules/7
    API-->>T2: 200, ETag W/"capsule-3"
    T1->>API: PATCH /capsules/7, If-Match W/"capsule-3"
    API->>DB: UPDATE capsule SET …, version = 4 WHERE id = 7 AND version = 3
    DB-->>API: 1 row updated
    API-->>T1: 200, ETag W/"capsule-4"
    T2->>API: PATCH /capsules/7, If-Match W/"capsule-3"
    API->>DB: UPDATE … WHERE id = 7 AND version = 3
    DB-->>API: 0 rows updated
    API-->>T2: 412 VERSION_MISMATCH
    T2->>API: GET /capsules/7 (reload, show changes, reapply)
```

**Pattern: optimistic concurrency control (version column + HTTP ETag / If-Match).** Edits are rare and short, so locking a row while a user types would be wasteful. A compare-and-set on `version` detects the conflict at write time; lifecycle edits also follow the ordered transaction locks above. A missing `If-Match` returns `428`. If the edited capsule was ACTIVE, the same transaction pauses it and invalidates the activation. Explicit reactivation creates the next activation (Flow 3 rejects stale approvals).

**Requirements:** REQ-FUNC-005, REQ-FUNC-012; scenario SC-07.

## Flow 6. Active-capsule limit under concurrent activation

**Context.** An owner with 19 active capsules sends two activation requests at once (two tabs or a double click). A naive `COUNT(*) < 20` check in both transactions would pass and leave 21 active capsules.

```mermaid
sequenceDiagram
    autonumber
    actor O as Owner
    participant API1 as API process 1
    participant API2 as API process 2
    participant DB as PostgreSQL

    par
        O->>API1: POST /capsules/A/activate
    and
        O->>API2: POST /capsules/B/activate
    end
    API1->>DB: BEGIN, SELECT account FOR UPDATE
    API2->>DB: BEGIN, SELECT account FOR UPDATE (waits)
    API1->>DB: SELECT count(*) FROM capsule WHERE owner = me AND state = ACTIVE, result 19
    API1->>DB: Activate A, committed active count becomes 20
    API1->>DB: COMMIT
    API1-->>O: 200 A ACTIVE
    DB-->>API2: lock granted
    API2->>DB: count = 20
    API2->>DB: ROLLBACK
    API2-->>O: 409 ACTIVE_CAPSULE_LIMIT
```

**Pattern: serialized check-then-act on an aggregate root.** Locking the owner account makes the active count and activation one critical section. The count is derived from Capsule rows; no duplicate counter needs maintenance. Every path entering or leaving ACTIVE follows the same locking discipline. The `Idempotency-Key` header additionally prevents a network retry from activating the same capsule twice.

**Requirements:** REQ-FUNC-006, REQ-FUNC-011; scenario SC-11.

## Flow 7. Single scheduler and recovery scan

**Context.** SRS §4.2 requires exactly one Celery Beat. During a redeploy two Beat containers may briefly overlap, and Redis may restart and lose queued tasks.

```mermaid
sequenceDiagram
    autonumber
    participant B1 as Beat (old)
    participant B2 as Beat (new)
    participant R as Redis
    participant W as Worker
    participant DB as PostgreSQL

    B1->>R: SET beat-leader B1 NX PX 60000
    R-->>B1: OK (leader)
    B2->>R: SET beat-leader B2 NX PX 60000
    R-->>B2: nil (standby)
    loop every 30 s while leader
        B1->>R: renew lease (only if value = B1)
        B1->>R: enqueue recover_and_evaluate
    end
    Note over B1: Old container stops, lease expires
    B2->>R: SET beat-leader B2 NX PX 60000
    R-->>B2: OK (new leader)
    Note over R: Redis restarts, queued tasks are lost
    B2->>R: enqueue recover_and_evaluate
    R->>W: recover_and_evaluate
    W->>DB: SELECT ACTIVE capsules due now, PENDING outbox rows, unfinished deletions
    W->>R: enqueue release / relay / cleanup tasks (idempotent, see Flows 2 and 4)
```

**Pattern: best-effort scheduler lease + reconciliation loop.** Deploy one Beat; an owner-token lease reduces overlap during redeploy. Renewal and release must compare the token. Lease expiry, pauses or Redis failure can still produce overlapping schedulers; this is neither distributed consensus nor a database failover guarantee. Correctness depends on the idempotent handlers from Flows 2 and 4, not the lease. The recovery scan rebuilds work from PostgreSQL, so no long-lived Celery countdown is the only record of a future release.

**Requirements:** REQ-REL-002, REQ-PERF-002, REQ-AVAIL-001; scenario SC-17.

## Pattern summary

| Pattern | Flows | Guarantee |
| --- | --- | --- |
| Pessimistic locking (`SELECT … FOR UPDATE`) with fixed lock order | 1, 2, 3, 6 | Serializes cooperating conflicting commands; safely retry aborted transactions. |
| Recheck after lock | 1, 2, 4 | Decisions use current, not stale, state. |
| Idempotent consumer + at-least-once delivery | 2, 4, 7 | Exactly one logical release and notice per event. |
| Unique constraint / `ON CONFLICT DO NOTHING` | 2, 3 | Duplicate logical inserts converge; eligibility still requires transactional checks. |
| Versioned tokens (activation id) | 3 | Stale approval links cannot authorize new activations. |
| Transactional outbox + polling publisher | 4, 7 | No lost or premature emails. |
| `SKIP LOCKED` competing consumers | 4 | Separate claims; ambiguous SMTP acceptance may still duplicate transport. |
| Five-attempt fixed retry schedule | 4 | Bounded SMTP retries over a 24-hour cycle. |
| Optimistic concurrency (ETag / version) | 5 | No lost updates between tabs. |
| Serialized check-then-act on aggregate root | 6 | Active-capsule limit holds under concurrency. |
| Scheduler lease + reconciliation | 7 | Reduces overlap; durable recovery tolerates duplicate scans and broker loss. |
