# Dead Drop: Data Model

**Status:** Logical design for the course MVP; no database schema or application behavior has been implemented or verified. Agreed design additions: 2026-12-03.

This model implements the [SRS](srs.md), the [architecture](architecture.md), and the existing [OpenAPI contract](api/openapi.yaml). It covers plain-text capsules, date/approval/inactivity conditions, verified-email participation, notifications, authentication, and recovery. Files, full revision archives, multi-host replication, and a streaming platform remain outside the MVP.

## 1. Model conventions

The two ER diagrams describe one logical model. Repeated entity names refer to the same entity. `PK`, `FK`, and `UK` mean primary key, foreign key, and unique key. All identifiers are opaque UUIDs; all instants use server UTC (`timestamptz` in PostgreSQL). `?` in the dictionaries means nullable. Diagrams show key fields; dictionaries add fields needed to explain behavior, rather than prescribing complete Django models or SQL migrations.

Email identities use one canonicalization rule for accounts, invitations, approvals, and notices: trim surrounding whitespace and compare case-insensitively; do not infer provider aliases. Participant records store the canonical email because an invitee need not have an account. Authorization resolves that email to a currently verified, active account on each request. Email changes are outside this MVP.

Identity fields are required for live records. A sanitized deletion tombstone may retain its UUID and removed/deleted status with email and credential fields cleared to null; it cannot be resolved as a live identity. Nullable diagram fields are specified in the dictionaries and cleanup rules.

Roles are relationships, not separate account types. An account may own capsules, receive others, and approve others. Recipient and approver rights on the same capsule are independent. Administrator status grants no implicit message access.

## 2. Domain ER diagram

```mermaid
erDiagram
    Account ||--o{ Capsule : owns
    Capsule ||--o{ ReleaseCondition : configures
    Capsule ||--o{ Activation : starts
    Capsule ||--o{ RecipientGrant : addresses
    Capsule ||--o{ ApproverAssignment : designates
    Activation ||--o{ Approval : scopes
    ApproverAssignment ||--o{ Approval : receives
    Account ||--o{ Approval : submits
    Capsule ||--o| ReleaseEvent : releases_once
    Activation ||--o| ReleaseEvent : authorizes

    Account {
        uuid id PK
        string canonical_email UK
        string status
        datetime verified_at
        datetime last_check_in_at
        datetime deleted_at
    }
    Capsule {
        uuid id PK
        uuid owner_id FK
        string title
        text message
        string state
        int version
        string policy_operator
        datetime deleted_at
        datetime purge_due_at
    }
    ReleaseCondition {
        uuid id PK
        uuid capsule_id FK
        string type
        datetime release_at
        int inactivity_days
    }
    Activation {
        uuid id PK
        uuid capsule_id FK
        datetime activated_at
        datetime invalidated_at
        datetime warning_started_at
        uuid warning_event_id
    }
    RecipientGrant {
        uuid id PK
        uuid capsule_id FK
        string canonical_email
        string status
        datetime removed_at
    }
    ApproverAssignment {
        uuid id PK
        uuid capsule_id FK
        string canonical_email
        string status
        datetime removed_at
    }
    Approval {
        uuid id PK
        uuid activation_id FK
        uuid assignment_id FK
        uuid account_id FK
        datetime approved_at
    }
    ReleaseEvent {
        uuid id PK
        uuid capsule_id FK, UK
        uuid activation_id FK, UK
        datetime released_at
    }
```

### 2.1 Domain entity dictionary

| Entity | Purpose and key fields | Relationships and constraints |
| --- | --- | --- |
| **Account** | Identity and account-wide inactivity baseline. `id`, unique `canonical_email`, `display_name?`, adaptive salted `password_hash`, `status` (UNVERIFIED, ACTIVE, SUSPENDED, DELETED), `verified_at?`, `last_check_in_at?`, `is_admin`, `created_at`, `deleted_at?`, `purge_due_at?`. | One owner has zero or many capsules. Deleted/suspended/unverified accounts cannot participate. Suspension and deletion revoke sessions. The latest check-in is domain state; audit rows are not its source of truth. |
| **Capsule** | The current editable message and lifecycle. `id`, required `owner_id`, `title`, `message`, `state` (DRAFT, ACTIVE, PAUSED, RELEASED, DELETED), positive `version`, `policy_operator?` (ALL, ANY), `created_at`, `updated_at`, `deleted_at?`, `purge_due_at?`. | Exactly one owner; zero or many historical activations. ACTIVE/RELEASED requires one non-invalidated activation. At most 20 ACTIVE capsules per owner. Drafts may be incomplete; activation requires 1–20,000 Unicode code points and non-whitespace content. No return from RELEASED to an earlier state. DELETED is internal; deleted objects are not exposed by the API's non-deleted state enum. |
| **ReleaseCondition** | One selected predicate. `id`, required `capsule_id`, `type` (DATE, APPROVAL, INACTIVITY), `release_at?`, `inactivity_days?`. | Unique `(capsule_id, type)`. An activated capsule has 1–3 distinct conditions. DATE alone carries `release_at`; INACTIVITY alone carries an integer interval of 1–365 days; APPROVAL uses assignments. A selected condition may be incomplete in a draft; activation validates required parameters, a future date within five calendar years, and one flat operator. |
| **Activation** | One confirmed evaluation run. `id`, required `capsule_id`, `activated_at`, `invalidated_at?`, `warning_started_at?`, `warning_event_id?`. | At most one non-invalidated activation per capsule, enforced by a partial unique constraint. ACTIVE/RELEASED capsules require it; DRAFT/PAUSED/DELETED have none. Pause, edit, or suspension invalidates the old activation. Reactivation creates a new UUID. No old message, policy, or participant snapshots are stored here. |
| **RecipientGrant** | Intended audience, including people who have not registered. `id`, required `capsule_id`, `canonical_email`, `status` (INVITED, DISMISSED, REMOVED), `created_at`, `removed_at?`. | Unique `(capsule_id, canonical_email)`; 1–10 identities on activation. The owner may be a recipient. INVITED means designated, not unverified: a matching verified account can read after release without a separate acceptance step. Dismissal/removal blocks access and notices. Explicit owner editing and reactivation may restore a grant before release. |
| **ApproverAssignment** | Current configured approver, including an unregistered invitee. `id`, required `capsule_id`, `canonical_email`, `status` (DESIGNATED, REMOVED), `removed_at?`. | Unique `(capsule_id, canonical_email)`; 1–10 when APPROVAL is selected. Owner email is excluded. Account deletion marks its assignment REMOVED and invalidates its approval; that required approver predicate remains unsatisfied until the owner edits and reactivates. Stored separately from recipient grants. Assignments exist while editing; approvals exist only for a confirmed activation. |
| **Approval** | A verified person's immutable confirmation for one activation. `id`, required `activation_id`, `assignment_id`, `account_id`, `approved_at`. | Unique `(activation_id, assignment_id)` and `(activation_id, account_id)`. The assignment and activation must belong to the same capsule; account email must match the assignment. Transactional validation covers these cross-row rules. Only current-activation approvals from currently active, verified designated accounts count. Repetition returns the same logical approval. |
| **ReleaseEvent** | Stable evidence of the single release. `id` (also the release notification event ID), required unique `capsule_id`, required unique `activation_id`, `released_at`. | Both parents must identify the same capsule. Inserted atomically with RELEASED state and logical notices. Never expires merely because the audit or inbox expires. Kept until capsule cleanup and protected recovery evidence make removal safe. |

### 2.2 Lifecycle and derived data

The selected conditions and participants belong to the current Capsule. They are frozen while ACTIVE; an edit atomically pauses the capsule and invalidates its activation before changing them. RELEASED content, rules, and participant sets cannot be edited. Previous Approval rows are cleared on invalidation, retaining only metadata-only audit evidence; obsolete assignments can then be removed. This avoids retaining an old participant list as an accidental revision archive.

The current activation is the single row with no `invalidated_at`; no second pointer is required on Capsule. API `activationId`/`activatedAt` come from it, and `releasedAt` comes from ReleaseEvent. API `version` and ETag use Capsule.version. These mappings add no endpoints or public response fields.

For inactivity, `baseline = max(activated_at, account.last_check_in_at)` with a missing check-in ignored. A warning may be committed only after the interval elapses. `warning_started_at` and a fresh `warning_event_id` are written with the owner's logical in-app warning; grace ends seven elapsed days later. A check-in clears warning progress on current ACTIVE activations, preserves approvals/dates, and starts a new cycle. The warning event ID distinguishes successive cycles in the same activation; a duplicate evaluation does not allocate another ID. No separate check-in history or inactivity-cycle table is needed.

`conditionStatus`, grace deadlines, participant dashboards, and active capsule counts are derived. They are not alternative stores of authorization. Owner-row serialization protects the 20-active-capsule limit without requiring a denormalized counter. An account deletion also invalidates its participation in other owners' capsules, including its existing approvals; a later account registered with the same email must not revive those grants or approvals automatically.

## 3. Operational ER diagram

```mermaid
erDiagram
    Account ||--o{ Session : authenticates
    Session ||--o{ RefreshToken : rotates
    Account ||--o{ OneTimeToken : verifies_or_recovers
    Account ||--o{ IdempotencyRecord : retries
    Capsule |o--o{ Notification : concerns
    Activation |o--o{ Notification : scopes
    Notification ||--o{ EmailAttempt : attempts
    Account |o..o{ AuditEvent : actor_reference
    Capsule |o..o{ AuditEvent : object_reference
    Capsule |o..o{ RecoveryRecord : protected_reference
    Account |o..o{ RecoveryRecord : protected_reference

    Session {
        uuid id PK
        uuid account_id FK
        datetime created_at
        datetime expires_at
        datetime revoked_at
    }
    RefreshToken {
        uuid id PK
        uuid session_id FK
        string token_hash UK
        datetime issued_at
        datetime used_at
    }
    OneTimeToken {
        uuid id PK
        uuid account_id FK
        string purpose
        string token_hash UK
        datetime expires_at
        datetime consumed_at
    }
    Notification {
        uuid id PK
        uuid capsule_id FK
        uuid activation_id FK
        uuid event_id
        string recipient_email
        string channel
        string status
        datetime created_at
        datetime completed_at
    }
    EmailAttempt {
        uuid id PK
        uuid notification_id FK
        int retry_cycle
        int attempt_number
        datetime started_at
        datetime finished_at
        string outcome
    }
    AuditEvent {
        uuid id PK
        uuid actor_ref
        uuid object_ref
        string event_type
        uuid correlation_id
        datetime occurred_at
    }
    RecoveryRecord {
        uuid id PK
        string kind
        uuid account_ref
        uuid capsule_ref
        uuid participant_ref
        uuid activation_ref
        uuid event_ref
        datetime occurred_at
    }
    IdempotencyRecord {
        uuid id PK
        uuid account_id FK
        uuid key
        string request_hash
        uuid resource_ref
        datetime expires_at
    }
```

Dashed audit/recovery edges indicate optional opaque references, not enforced database foreign keys. A record may concern an account, capsule, participant grant, session, or notification; its target may already have been purged. RecoveryRecord is a logical entity in protected storage outside the snapshot being restored. A copy inside that same snapshot alone does not satisfy recovery requirements. Notification has an email identity rather than an Account FK, so both channels can be recorded before registration.

### 3.1 Operational entity dictionary

| Entity | Purpose and key fields | Constraints and lifecycle |
| --- | --- | --- |
| **Session** | Revocable login family: `id`, required `account_id`, `created_at`, absolute `expires_at`, `revoked_at?`. | Expiry is at most seven elapsed days after login; rotation does not extend it. Every authenticated operation checks account status, session expiry and revocation even if its access token remains cryptographically valid. |
| **RefreshToken** | Rotation/replay evidence: `id`, required `session_id`, unique `token_hash`, `issued_at`, `used_at?`. | Only one unused token per session, enforced by a partial unique constraint. Rotation locks the session, consumes the old token, and inserts the replacement atomically. Reusing a consumed token revokes the session. Store hashes only; retain consumed hashes through the family's absolute expiry. |
| **OneTimeToken** | Email verification or password recovery: `id`, required `account_id`, `purpose` (VERIFY_EMAIL, RESET_PASSWORD), unique `token_hash`, `created_at`, `expires_at`, `consumed_at?`. | Single use, checked atomically. Verification expires within 24 hours; recovery within one hour. Replacement invalidates earlier same-purpose tokens. Never store raw tokens in logs or audit. |
| **Notification** | One durable event-recipient-channel notice; EMAIL rows also form the transactional outbox. `id`, `event_id`, `kind`, `recipient_email`, `channel` (IN_APP, EMAIL), `capsule_id?`, `activation_id?`, `status`, `created_at`, `read_at?`, `retry_cycle`, `cycle_started_at?`, `next_attempt_at?`, `lease_until?`, `claim_token?`, `completed_at?`. | Unique `(event_id, recipient_email, channel)`. IN_APP is AVAILABLE or SUPPRESSED. EMAIL is PENDING, IN_FLIGHT, ACCEPTED, FAILED, or SUPPRESSED; ACCEPTED means SMTP acceptance only. Capsule and activation are optional for account notices. Activation-scoped notices must reference the same capsule. A verified matching identity sees its in-app rows after registration. No capsule text or bearer grants appear in notices. |
| **EmailAttempt** | One reserved transport attempt: `id`, required `notification_id`, `retry_cycle`, `attempt_number`, `started_at`, `finished_at?`, `outcome?`, sanitized `error_code?`. | Unique `(notification_id, retry_cycle, attempt_number)`; numbers 1–5. Reserve durably before network I/O; an ambiguous/crashed attempt consumes budget. A failed notice may start a fresh administrator retry cycle under the same notification lock. No raw SMTP body or token is recorded. |
| **AuditEvent** | Metadata-only explanation: `id`, `event_type`, `occurred_at`, `actor_ref?`, `object_ref?`, `correlation_id`, `outcome`. | Includes activation, approval, check-in, release, suspension/restoration, deletion, and admin retry. Opaque references survive target cleanup without retaining email/text. Expires 90 days after the event. It is not the authoritative release, approval, or restoration ledger. |
| **RecoveryRecord** | Protected evidence: `id`, `kind` (ACCOUNT_DELETED, CAPSULE_DELETED, ACCESS_REMOVED, RELEASE_COMMITTED), applicable opaque `account_ref?`, `capsule_ref?`, `participant_ref?`, `activation_ref?`, `event_ref?`, `occurred_at`. | Removal evidence identifies the affected grant/role, not merely an account. Release evidence identifies the capsule, activation and release event/time. No message, email, credential, or full policy snapshot. Protected records must be reconciled before API/worker startup after restore. See §4.3 for retention and uncertain-write handling. |
| **IdempotencyRecord** | Bounded replay for create/activate: `id`, required `account_id`, `key`, `operation`, `resource_ref?`, `request_hash`, `response_status`, `response_snapshot`, `created_at`, `expires_at`. | Unique `(account_id, key)` as in the existing contract. Fingerprint covers method, target, body and applicable If-Match version. The same request returns its original result for 24 hours; a changed fingerprint returns IDEMPOTENCY_KEY_REUSED. Concurrent retries serialize on this key; domain result and replay record commit together. Current authorization is checked before replay. A response snapshot containing capsule text is classified as content and invalidated immediately on deletion/access loss. |

Notification `kind` uses the existing API categories: INVITATION, APPROVAL_REQUEST, INACTIVITY_WARNING, CAPSULE_RELEASED, ACCOUNT_NOTICE. Domain transitions allocate a stable event ID in their transaction; retries reuse it. ReleaseEvent.id and Activation.warning_event_id provide durable identities for their respective events. Other event IDs originate from the recorded activation or account action, not from each transport attempt.

## 4. Data retention policy

These are project policies, not a statement of jurisdiction-specific legal compliance. SRS §6 establishes the existing 30-day primary cleanup, 30-day backup expiry and 90-day audit bounds. The inbox, delivery-history, log and obsolete-activation limits below are the agreed data-model additions. Ordinary expiry is overridden by earlier account/capsule deletion where personal data is involved.

### 4.1 Classification and expiry matrix

| Class | Entities or storage | Retention clock and limit | Disposal and exceptions |
| --- | --- | --- | --- |
| **Live identity and content** | Account, Capsule, ReleaseCondition, RecipientGrant, ApproverAssignment, current Activation, valid Approval, ReleaseEvent | No automatic expiry while needed by a non-deleted account/capsule; release alone does not start a deletion timer. | Opening after years is permitted within the product's preservation limitations. Access still requires current authorization. No claim of indefinite preservation or decade-scale durability. |
| **Deletion pending** | Deleted accounts/capsules and their dependent personal data, including cached response snapshots | Immediate access revocation at deletion commit; purge no later than 30 elapsed days after the request. | Delete text, identity fields, rules, grants, approvals, sessions/tokens and related personal notification/delivery data. Clear replay snapshots and cancel applicable work immediately. Keep only necessary opaque recovery evidence. A tombstone may survive without email/title/text/password. |
| **Obsolete activation metadata** | Invalidated Activation | Up to 90 days from `invalidated_at`. | Clear old Approval rows on invalidation; suppress old notices immediately. Remove expired activation references from any remaining operational records before purging the activation. Current/released evidence is excluded from this expiry. |
| **User inbox** | IN_APP Notification | Up to 90 days from `created_at`, including unread rows and unregistered invitees. | Inbox expiry never removes a grant, current approval request, warning baseline, or available capsule. Late registrants can still find those through current-state dashboards. Suppression may remove a notice earlier. |
| **Terminal delivery history** | EMAIL Notification in ACCEPTED, FAILED or SUPPRESSED and its EmailAttempt rows | Up to 90 days from the notification's `completed_at`. | Attempts are purged with the notice. Admin retry starts a new cycle and clears completion time; after it terminates, the new completion time starts retention again. Older cycles remain subordinate to that notice's retention. |
| **Unfinished work** | PENDING/IN_FLIGHT Notification, unfinished EmailAttempt, deletion jobs represented by deletion deadlines | Until completed, failed, suppressed or safely reconciled; no age-only purge. | Recover expired claims and expose old pending work to operators. The five-attempt budget still applies. Invalidated/deleted work is suppressed rather than retried indefinitely. |
| **Security state** | Session and RefreshToken; access token in browser memory | Session authorization ends at revocation or absolute expiry, at most seven days from login. | Retain session/replay hashes until absolute expiry, then purge. Revocation does not delete hashes early. Access tokens last 15 minutes and are never persistently stored by the browser. Account deletion overrides normal retention. |
| **One-time credentials** | OneTimeToken | VERIFY_EMAIL: at most 24 hours; RESET_PASSWORD: at most one hour from creation. | Reject consumed/replaced/expired tokens immediately; purge by original expiry. Keep only token hashes while needed. |
| **Request replay** | IdempotencyRecord | 24 hours from request commit. | Expired keys may be reused as new requests. Delete sensitive snapshots sooner if authorization is removed; no historical content archive. Never serve a cached success to a now-forbidden caller. |
| **Audit metadata** | AuditEvent | Up to 90 days from `occurred_at`. | Purge independently of capsule lifetime. No text, raw email bodies, tokens, passwords, or recovery URLs. |
| **Technical diagnostics** | API/worker logs and error reports, outside relational entities | Up to 30 days from log/event creation. | Apply rotation/expiry at the log sink as well as on host. Exclude message text, credentials, raw email bodies and unnecessary email addresses; use correlation IDs. |
| **Backup snapshots** | Daily encrypted off-host backups | At most 30 days from backup creation. | Enforce expiry on all copies, including drill/staging copies. A backup just before primary purge at day 30 can retain text until day 60 after the deletion request. Never extend expiry by copying an old backup. |
| **Protected recovery evidence** | RecoveryRecord outside the restored snapshot | At least 60 days from a deletion/removal; longer while any retained snapshot can resurrect that state. | Keep RELEASE_COMMITTED evidence for the lifetime of its capsule and until all snapshots that could replay the release have expired. Remove markers only after verifying snapshot expiry and reconciliation coverage. No content or direct identity fields. |
| **Transient coordination** | Redis tasks/leases, worker memory | A task's processing/visibility lifetime; scheduler lease is 60 seconds and renewed only by its owner. | Carry identifiers only; expire/release claims. Redis loss triggers PostgreSQL recovery scans. Redis is neither a content archive nor the durable retention ledger. |

These limits apply across database rows, caches, exports, logs and delivery metadata. Ordinary database deletion does not itself prove disk-level erasure or backup expiry: encrypted storage, backup lifecycle enforcement, and deployment verification remain necessary under REQ-SEC-004 and REQ-COMP-001. No unrequested archival exports are created by this design.

### 4.2 Referential cleanup and access removal

Foreign keys must not make a 30-day purge depend on a 90-day history expiry. Capsule purge removes its conditions, grants, assignments, approvals and personal notices/attempts; any retained release evidence is converted to the minimal protected recovery representation before removing relational parents. Session cleanup removes its refresh tokens. Account cleanup removes its credentials and owned capsule data and revokes its roles on other capsules without deleting other owners' messages. Audit and recovery references deliberately do not cascade as content copies.

Removing a recipient's access suppresses notices and records a protected grant-specific marker immediately. Retain the minimum grant identity/status needed to enforce opt-out while the capsule exists; do not purge an opt-out merely because an inbox notice or backup marker expired. Explicit owner re-invitation before release replaces the old removed relationship with a newer authorized grant generation (a new grant UUID), so replaying an old removal marker cannot remove a legitimately restored grant. Deleted-account removal covers both recipient and approver roles: clear their email fields within 30 days, leaving only opaque removed tombstones where needed. An erased approver designation remains unsatisfied until the owner replaces it. A newly registered account cannot match those erased relationships, and explicit re-invitation uses a new UUID.

### 4.3 Deletion and restoration sequence

1. Serialize on the affected account/capsule, mark deletion or access removal, revoke sessions where applicable, suppress queued work, and record the recovery obligation. Successful application deletion immediately prevents further reads/release/approval; a previously delivered email or downloaded copy cannot be recalled.
2. Export minimal recovery evidence to independently protected storage. A PostgreSQL row and an external recovery store do not share one atomic commit. Track a reconciliation watermark outside restored snapshots; if evidence publication is incomplete or its coverage cannot be established after a failure, keep affected records inaccessible and evaluation stopped until reconciliation establishes a safe state. Never claim that an asynchronous copy alone eliminates this failure window. The same gate covers release evidence.
3. Purge primary personal data by the 30-day deadline. Recovery evidence contains only opaque references, action type and time. Backup expiry limits any retained text to the stated maximum 60-day deletion window.
4. Restore with public access and background evaluation disabled. Load protected deletion, role-removal and release records; apply them idempotently before reopening. Known releases remain released without new logical notices. If a released capsule's data is absent or cannot be reconciled, deny access rather than reconstruct its text or silently release it again.
5. Verify primary cleanup, snapshot expiry and evidence coverage before expiring recovery markers. Ordinary audit/inbox expiry does not authorize deletion of recovery evidence.

## 5. Consensus, batching, streaming, and consistency

### 5.1 Consensus and coordination

Distributed consensus is agreement among replicas about a common state or decision despite failures. This MVP has one authoritative PostgreSQL instance and does not implement Raft, Paxos, quorum replication, or automatic database failover. Human approvals are a domain predicate: **every** designated approver must be verified, active and have approved the current activation. An inactive/removed designation remains unsatisfied until owner editing and reactivation; it is not silently excluded from the required set. This is not a distributed consensus protocol or a majority vote.

One deployed Beat process owns periodic scans. The Redis lease in [concurrency Flow 7](concurrency.md#flow-7-single-scheduler-and-recovery-scan) is best-effort coordination during overlap: renewal and release compare the owner token, but expiry, process pauses or Redis failure can still permit overlapping schedulers. PostgreSQL state guards and idempotent handlers keep duplicates safe. Redis documents the assumptions and limitations of [distributed locks](https://redis.io/docs/latest/develop/clients/patterns/distributed-locks/); a lease is not a consensus or database-availability guarantee.

### 5.2 Batching

| Work | Initial batch and scheduling | Transaction boundary and correctness |
| --- | --- | --- |
| Evaluation and recovery scan | Every 30 seconds; read at most 50 candidates per page in stable `(due_time, id)` order and continue through due pages. | Each capsule is rechecked and committed separately. Discovery must include every selected predicate, pending warning/grace deadline and current approval change; do not check only DATE conditions. |
| EMAIL outbox | Claim at most 50 due rows per transaction, ordered by `(next_attempt_at, id)`, using `FOR UPDATE SKIP LOCKED`. | Reserve attempts and claims durably, commit, then perform bounded SMTP I/O outside the transaction. Persist results in a short transaction conditional on the claim token. An expired claim is recovered from PostgreSQL. |
| Retention cleanup | Scan every 30 seconds, delete at most 50 eligible records per transaction, and continue in stable deadline/ID order. | Recheck status/deadline and dependent records before purge. Pending work, current approvals, active warning state and protected evidence are excluded from age-only cleanup. |

Fifty is an initial processing limit, not a throughput guarantee or one-page-per-tick limit. All due pages must progress; rows that remain ineligible must not permanently occupy the first page. Measure backlog age and release latency at the SRS reference load before claiming the 60-second target. Email worker concurrency and bounded timeouts must prevent claims from expiring merely while a batch waits for its turn.

SMTP retry times follow REQ-FUNC-025: initially, then approximately 5 minutes, 30 minutes, 2 hours and 24 hours **from the first attempt**, at most five attempts per cycle. If an outage crosses several slots, make one next eligible attempt rather than bursting all missed slots; do not extend the cycle past its final scheduled slot except for processing that final due attempt after recovery. Permanent rejection may fail immediately. An administrator starts a fresh bounded cycle atomically, deduplicated against in-flight work.

### 5.3 Streaming and event flow

The MVP uses an asynchronous event flow rather than a durable replayable streaming platform:

`API/domain transaction → PostgreSQL Notification outbox → after-commit dispatch → Redis → Celery worker → SMTP/result transaction`

Each release commits domain state and one logical notice per recipient/channel together. Django's [atomic transactions and on_commit callbacks](https://docs.djangoproject.com/en/stable/topics/db/transactions/) provide the transaction boundary and dispatch hook; the callback is not itself a durable queue. A scan republishes pending rows after broker/dispatch failure. Workers load current state by identifier, suppress obsolete work, and tolerate repeated or reordered tasks. Celery's [task documentation](https://docs.celeryq.dev/en/stable/userguide/tasks.html) explains idempotency, late acknowledgement and the worker-loss exceptions: `acks_late` alone is not a universal crash-redelivery guarantee. Database reconciliation remains mandatory.

No Kafka, Redis Streams, event-time windows, historical event replay, WebSocket feed or event-sourced reconstruction is required. Batching and this event flow coexist: a stream of work may be claimed in bounded batches. Redis queue order never decides whether someone may read a capsule.

### 5.4 Consistency and conflict handling

| Boundary | Required behavior | Mechanism |
| --- | --- | --- |
| Capsule state, release and access decisions | Use committed current state; never grant early or fail open. | Primary database reads, atomic transactions, eligibility recheck under ordered locks, unique ReleaseEvent. |
| Owner check-in, release, pause, edits and suspension | One serialized outcome for conflicting commands. | Lock affected Account rows in UUID order, then Capsule rows in UUID order, then Activation/dependent rows. Approval locks its actor; release using APPROVAL also locks all required approver accounts so suspension/deletion cannot change eligibility mid-decision. Discover the lock set before locking and revalidate membership after acquiring locks; retry if it changed. Retry transactions aborted by deadlocks. |
| Concurrent draft editing | Reject lost updates. | Capsule.version and existing ETag/If-Match semantics; stale writes return 412, missing precondition 428. |
| Approval and activation | No duplicate weight or stale authorization. | Current activation check, same-capsule validation and unique approval keys inside the transaction. |
| Outbox processing | At most one logical notice; delivery can lag or repeat. | Stable event identity, unique `(event_id, recipient_email, channel)`, claim tokens and bounded retry cycles. |
| SMTP and user inbox | No atomic commit with PostgreSQL. | An ambiguous SMTP outcome may duplicate email; ACCEPTED does not prove inbox delivery or reading. Recheck applicability just before send; an already-started network send cannot be recalled by a later deletion. |
| UI status | Responses reflect committed state when read; an open page may become stale. | Refresh/reload and server-side authorization for every action; no new real-time UI transport. |
| Broker failure or database failure | Redis loss delays work; DB failure rejects affected operations. | Rebuild work from PostgreSQL; do not authorize from cached task payloads. |

Use PostgreSQL READ COMMITTED with these explicit locks and uniqueness constraints; do not describe the default isolation level as globally serializable. PostgreSQL documents [statement snapshots at READ COMMITTED](https://www.postgresql.org/docs/current/transaction-iso.html) and [row locking and deadlocks](https://www.postgresql.org/docs/current/explicit-locking.html). The design serializes specified conflicting operations; implementation must prove that every path follows that discipline. It does not promise a globally linearizable distributed service.

Notification delivery and external monitoring are eventually updated under healthy operation, with the bounded email retry policy. Domain transitions are transactional. No replicated-data CAP availability claim is made: the single database/host remains a failure boundary, and backups provide recovery rather than live failover.

## 6. Verification and acceptance scenarios

These are **planned application checks**, not passed runtime tests. Documentation acceptance checks verify the model and references only.

| Scenario | Expected invariant | SRS trace |
| --- | --- | --- |
| Invite an unregistered recipient/approver, release, then register the matching verified email. | Activation/release does not require prior registration; independent current grants determine access/actions, even after inbox expiry. | SC-06, SC-12 |
| Use one account as recipient and approver; try approving as owner or reading as approver alone. | Roles are independent; owner approval and implicit approver read access fail. | SC-06, SC-09, SC-12 |
| Edit or pause A1, then reactivate as A2; submit an old approval URL. | Old approval is invalid, new activation UUID is required, old text is not archived. | SC-07, SC-09 |
| Double-submit an approval or run duplicate release tasks; expire old notices and replay old tasks. | One approval per identity/activation and one release; notice expiry cannot regenerate historical release notices. | SC-09, SC-11, SC-13 |
| Race check-in, edit, deletion or suspension against release in both lock orders. | Recheck committed state; no early release, lost update or post-deletion read. Deleting/suspending an approver cannot leave an approval eligible in a later decision. | SC-11, SC-14, SC-15 |
| Run two activations when an owner has 19 ACTIVE capsules. | Exactly one succeeds; the count never reaches 21. | SC-04, SC-11 |
| Reset inactivity repeatedly, including after a delayed warning. | Fresh event ID per cycle, one warning per cycle, seven full days from committed warning, dates/approvals preserved. | SC-10 |
| Kill worker before/after commit, lose Redis, expire a delivery claim, or time out after SMTP acceptance. | Recover pending work, enforce five reserved attempts, allow duplicate transport only, and never duplicate domain release. | SC-13, SC-17 |
| Test just before/at each TTL and run a cleanup backlog exceeding 50 records. | Every retention class expires on its own clock; unfinished work and authoritative current state survive. A day-30 snapshot expires by deletion day 60. | SC-15, SC-16 |
| Delete an account, register its email again; remove a grant, then explicitly restore it before release. | No implicit restoration from email matching; a new authorized grant generation survives replay of the old removal marker. | SC-06, SC-12, SC-15 |
| Restore snapshots before removal/release, including interrupted external evidence publication. | Reconcile protected evidence before access/evaluation; uncertain coverage stays closed; no resurrected access or repeated release. | SC-15, SC-17 |
| Retry create/activate with the same key before/after edits, deletion and 24-hour expiry. | Exact supported replay within the window, changed fingerprint rejected, current authorization enforced, sensitive cached copies purged. | SC-07, SC-11, SC-15 |

Documentation acceptance: both Mermaid ER blocks parse; every declared entity has a dictionary entry and retention class; names, optional relationships and uniqueness rules agree; local links/anchors resolve; retry examples agree with SRS/OpenAPI; `git diff --check` passes. Database constraints, performance, storage encryption, actual TTL execution and restore correctness require later implementation and deployment tests.
