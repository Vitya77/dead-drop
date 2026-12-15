# Dead Drop: Resiliency Model

Baseline: 2026-12-03. Clarified on 2026-12-15 to separate errors from causes, detail diagnostic codes and summarize interaction conclusions. This design covers the text-only course MVP public demo on Vercel, Supabase and one OCI Docker Compose backend VM: **8 logical interactions and 24 failure scenarios**. Ratings describe residual impact with planned safeguards. Frequency, affected population and recovery times are explicit design assumptions. Application fault-injection tests have not been executed.

## 1. Deliverables and source baseline

- [RMA workbook](../outputs/dead-drop-resiliency-20261203/dead-drop-rma.xlsx): populated copy of the supplied RMA-Workbook.xlsx v4.1 template.
- [CID image](assets/resiliency-cid.png) and [Graphviz rendering source](diagrams/resiliency-cid.dot). The Mermaid below models the same nodes, routes and IDs. Rebuild the PNG with `rtk proxy dot -Tpng -Gdpi=150 docs/diagrams/resiliency-cid.dot -o docs/assets/resiliency-cid.png`.
- Source baseline: [SRS](srs.md), [architecture](architecture.md), [concurrency patterns](concurrency.md), [data and recovery model](data-model.md), [Deployment Model](deployment.md), and [API errors](error-handling.md). Template examples are not requirements for Dead Drop.
- The [Monitoring & Alerting Model](monitoring-alerting-model.md) defines operational signals, thresholds, independent R9 sampling and response runbooks. It adds no scored interaction or runtime evidence to this RMA.

## 2. Component Interaction Diagram

![Dead Drop Component Interaction Diagram](assets/resiliency-cid.png)

```mermaid
flowchart TB
    browser["Browser: owner / recipient / approver / admin"]
    subgraph vercel["Vercel managed platform"]
        edge["HTTPS edge: same-origin API rewrite"]
        next["Next.js UI serving"]
        edge -.->|"UI: context only"| next
    end
    subgraph host["OCI backend VM: shared backend failure boundary"]
        proxy["Caddy HTTPS ingress"]
        api["Django API: authorization and domain commands"]
        beat["One Beat: 30-second scan requests"]
        redis[("Redis: identifier-only broker")]
        workers["Celery workers: evaluation / relay / cleanup"]
        backup["Backup / restore: reconcile before reopening"]
        proxy -->|"I1: private HTTP continuation"| api
        api -->|"I3: publish wake-ups"| redis
        workers -->|"I3: publish wake-ups"| redis
        beat -->|"I4: scan requests"| redis
        redis -->|"I5: consume tasks"| workers
    end
    db[("Supabase PostgreSQL: authoritative state / pending work")]
    smtp["Brevo SMTP; Mailpit only locally"]
    offhost[("Private OCI Object Storage: encrypted backups / protected evidence")]
    browser -->|"I1: HTTPS requests / responses"| edge
    edge -->|"I1: HTTPS /api/v1 continuation"| proxy
    api <-->|"I2: TLS reads / atomic commands"| db
    workers <-->|"I6: TLS evaluate / claim / commit"| db
    workers -->|"I7: STARTTLS transport"| smtp
    db <-->|"I8: TLS export / restore"| backup
    backup <-->|"I8: HTTPS backup / restore / reconcile"| offhost
```

IDs identify logical dependency interactions, not individual API endpoints or user clicks. I1 combines browser, Vercel TLS/rewrite routing, cross-provider HTTPS and Caddy/private API ingress. I3 groups publication by API and worker producers; I5 separately covers consumption. I8 is the operational backup/restore and recovery-evidence path, not direct database replication or an atomic cross-store transaction. The unnumbered UI edge provides context. Next.js UI-serving failures and independent recovery-evidence publication failures are not separately scored. Brevo delivers real public-demo mail. Mailpit substitutes only locally and does not establish external deliverability.

The OCI VM, disk and clock share one backend failure boundary. Vercel, Supabase, DNS, Brevo and Internet paths add independent or correlated failures. VM loss interrupts several interactions but leaves Supabase data intact; destructive database loss requires backup restore. Off-host OCI recovery storage still shares OCI account/region risk. These rows are not independent probabilities and must not be summed. No live replica or automatic backend failover is claimed. Server-clock faults remain a dependency assumption, not another scored interaction.

## 3. Interaction inventory

| ID | Component / Dependency Interaction | Interaction Description | Failure IDs |
| --- | --- | --- | --- |
| I1 | Browser -> API | Authenticated HTTPS through Vercel rewrites and Caddy to Django. Includes DNS, both TLS hops and cross-provider networking; Django owns authorization and state changes. | F1.1, F1.2, F1.3 |
| I2 | API <-> PostgreSQL | Verified-TLS session-pooler access to Supabase for authoritative reads and transactions. Network failure, project pause and quotas can interrupt access; commit determines success. | F2.1, F2.2, F2.3 |
| I3 | API / workers -> Redis | Publish identifier-only task wake-ups, normally after database commit. Durable pending work stays in PostgreSQL; Redis acceptance does not determine domain success. | F3.1, F3.2, F3.3 |
| I4 | Celery Beat -> Redis | The single scheduler requests evaluation and database-backed recovery scans every 30 seconds. The best-effort lease reduces duplicate scheduling but is not the correctness boundary. | F4.1, F4.2, F4.3 |
| I5 | Redis -> workers | Workers consume repeatable Celery tasks containing identifiers. Delivery may be repeated or lost; durable scans and idempotent processing recover domain work. | F5.1, F5.2, F5.3 |
| I6 | Workers <-> PostgreSQL | Workers use verified TLS to Supabase, claim durable work and atomically evaluate eligibility, commit release/notices or clean up using shared Django rules. | F6.1, F6.2, F6.3 |
| I7 | Workers -> SMTP | Use Brevo STARTTLS outside domain transactions after a durable claim. SMTP acceptance proves neither inbox delivery nor release; quota and sender status are dependencies. | F7.1, F7.2, F7.3 |
| I8 | PostgreSQL <-> off-host backup | A VM timer exports Supabase over TLS and exchanges encrypted snapshots with private OCI storage. Reconcile independent evidence before reopening; this is not replication or an atomic cross-store transaction. | F8.1, F8.2, F8.3 |

## 4. Rating method and assumptions

The workbook retains the supplied Effects, Portion Affected, Detection, Resolution and Likelihood choices and weights. Testing is a status field, not an extra risk multiplier. All 24 rows use **No - This is not tested today but a test could be developed.** Planned tests below are proposals, not passed results.

- **Effects** describes remaining user-visible impairment after the planned response. A prevented stale-state release can have low residual impact without proving the prevention works; its unmitigated confidentiality consequence remains stated. Backup protection gaps include conditional data loss on a later host failure so latent risk is not scored as harmless.
- **Portion Affected** uses all service users as the denominator. Fewer than 2% assumes an isolated request/task/recipient; 2-50% assumes a cohort awaiting background/email work; more than 50% assumes a shared core dependency or broad restore gate. There is no measured usage distribution. A wider actual cohort requires rerating.
- **Detection** runs from the observable fault or configured alert threshold to detection. Numeric detection bands are target assumptions conditional on full planned monitoring. Demo gap D-01 remains open: independent one-minute authenticated sampling has an R9 design but is not implemented/verified; current in-host/provider checks cannot bound detection of host/Vercel/DNS loss. These bands are not measured demo performance. For F8.1, the clock starts at the backup-age threshold; it does not promise detection of every failed backup job within five minutes. For F8.2, 5-15 minutes starts when a restore drill attempts the snapshot, and does not bound dormant corruption before that drill. The monitoring model now schedules an initial restore drill, every 30 days while operated, and after backup format/key/schema changes; that planned cadence does not eliminate dormant corruption risk.
- **Resolution** is the assumed time after detection to restore the affected workflow safely. It includes reconnecting/restarting components, reconciliation and any required next email retry slot. The template's “More than 45 min” band has no upper bound; it cannot demonstrate the 24-hour RTO.
- **Likelihood** is an ordinal annual frequency estimate for the initiating scenario in this deployment: 1 = less than once a year; 2 = multiple times a year; 3 = more than once a month. It is not measured probability and does not estimate the chance that a safeguard is defective.

`IMPACT = Effect weight × Portion weight × (Detection weight + Resolution weight)`

`RISK = IMPACT × Likelihood weight`

Template categories remain 1 for 0-18, 2 for 21-54, and 3 for 56-189. This document calls them low, medium and high respectively. The gaps are retained: the supplied discrete weight combinations cannot produce scores in those gaps. Invalid/missing required inputs leave the calculated result unavailable instead of appearing as a healthy zero; an explicitly selected zero-effect input produces a real zero.

### Existing acceptance targets

| Target | Meaning and boundary |
| --- | --- |
| Ordinary API p95 ≤ 2 seconds | Successful ordinary operations under the SRS reference load, with unexpected errors below 1%. |
| Release ≤ 60 seconds | From authoritative eligibility to committed release during healthy operation, and for overdue eligible capsules once all services recover. SMTP completion is separate. |
| Availability ≥ 99% per calendar month | A one-minute sample requires an authenticated read and scheduler/worker progress no more than 60 seconds stale. Missing samples and maintenance count unavailable. SMTP failure is reported separately. |
| RPO ≤ 24 hours; RTO ≤ 24 hours | Daily usable encrypted off-host recovery points and a timed restore of the complete service. Destructive database loss can still lose data inside the RPO window; VM loss alone does not erase Supabase data. |
| Inactivity grace = seven elapsed days | Starts when the warning is durably created, including after an outage. SMTP failure does not shorten or extend it. |

These are SRS targets, not observed results. D-01 leaves independent availability measurement open; the free demo differs from the performance reference fixture. The workbook's timing bands do not replace acceptance evidence.

## 5. Failure model

Workbook column A contains the interaction ID; column C starts with the unique failure ID. Columns D and E separate the **error / observed symptom** from its **cause**. Column O contains response, detection and recovery; column P details error codes and diagnostic signals. The original scoring columns F-N and their scales are retained. Effects, population, detection, resolution and likelihood below use the same categorical values as the workbook.

### Error identifiers and diagnostic codes

An **error** is the observable failed or uncertain interaction; its **cause** is the condition that produced it. One symptom can have several possible causes. Diagnose the cause from the indicated evidence before retrying.

| Identifier / code layer | Meaning and use |
| --- | --- |
| I1-I8; F1.1-F8.3 | Model interaction and scenario identifiers. A failure ID locates the analysis and planned test; it is not a runtime API code. |
| HTTP status + Problem Details `code` | The API contract defines e.g. 429 `RATE_LIMITED`, 503 `SERVICE_UNAVAILABLE`, 500 `INTERNAL_ERROR`, 412 `VERSION_MISMATCH` and 409 `IDEMPOTENCY_KEY_REUSED`. Record status, code and `traceId` when present. Gateway errors may not contain a Django problem body. |
| PostgreSQL SQLSTATE | Five-character database diagnostics; connection/TLS failures before a server response may have none. Keep these internal rather than returning database details to a client. |
| Redis / client exception | Broker authentication/permission diagnostics or a connection/timeout exception. They do not prove that an earlier domain transaction failed or a timed-out publish was rejected. |
| SMTP reply / EmailAttempt diagnostic | SMTP replies classify transport outcomes. The current attempt record stores sanitized exception classes, `smtp <code>`, `recipients refused` or `LEASE_EXPIRED` depending on the path; it does not uniformly persist numeric SMTP replies. Acceptance is separate from inbox delivery. |
| No native error code | A stopped process, duplicate successful publish, lost queue or stale eligibility can be silent. Use completed-progress age, authoritative state and the named monitoring signal. Never manufacture an HTTP code when no reply was received. |

The tables describe diagnostic possibilities and the intended model response, not a universal implemented exception mapping. [API constants](../backend/core/constants.py), [exception handling](../backend/core/errors.py), [maintenance gate](../backend/core/middleware.py) and [email delivery](../backend/notifications/delivery.py) establish the current code paths. For example, an unhandled database exception currently becomes 500 `INTERNAL_ERROR`; the model's 503 `SERVICE_UNAVAILABLE` response requires an explicit mapping. Monitoring IDs refer to planned controls in the [Monitoring & Alerting Model](monitoring-alerting-model.md).

Protocol meanings: [PostgreSQL SQLSTATE catalog](https://www.postgresql.org/docs/current/errcodes-appendix.html), [Redis ACL errors](https://redis.io/docs/latest/operate/oss_and_stack/management/security/acl/), [SMTP reply codes, RFC 5321 §4.2.3](https://datatracker.ietf.org/doc/html/rfc5321#section-4.2.3), [Celery exceptions](https://docs.celeryq.dev/en/stable/_modules/celery/exceptions.html) and [Docker exit signals](https://docs.docker.com/reference/cli/docker/container/ls/#filter-by-exit-signal). Provider quotas and SMTP replies must be interpreted from the actual safe diagnostic; these examples do not assign a fixed Brevo quota code.


### I1: Browser -> API

| Failure ID | Error / observed symptom | Cause | Error codes / diagnostic signals |
| --- | --- | --- | --- |
| F1.1 | Browser cannot reach the HTTPS API endpoint. | DNS resolution, certificate validation, Vercel quota/rewrite or Caddy routing fails. | No HTTP response for DNS/TLS/connect failures. A responding gateway may return HTTP 502/503/504 without a Django problem body. HTTP 503 SERVICE_UNAVAILABLE applies only when the application emits it. |
| F1.2 | Browser times out and the result of a mutation is unknown. | The database commit succeeds, then the network loses the API response. | No received HTTP status/code. On reconciliation: HTTP 412 VERSION_MISMATCH means stale If-Match; HTTP 409 IDEMPOTENCY_KEY_REUSED means the original key was reused with a different payload. Neither proves the original write failed. |
| F1.3 | API requests are throttled, time out or fail under load. | Request bursts, slow handlers or exhausted API process capacity exceed available resources. | HTTP 429 RATE_LIMITED: wait for Retry-After. HTTP 503 SERVICE_UNAVAILABLE: temporary service failure when mapped by the application. Gateway 502/504 or a client timeout may have no API code. |

#### F1.1: HTTPS endpoint unavailable

**Response:** Show service unavailable without claiming a save or check-in succeeded. Preserve the current form in memory. Never bypass TLS or access checks.

**Residual effect:** Interactive reads and commands are unavailable. Background release may continue if the host and workers remain healthy.

**Detection:** Inspect provider/routing errors and test frontend HTTPS. Independent R9 synthetic reads and missing-result alerts are planned under the monitoring model; D-01 stays open until their acceptance evidence exists. Current host checks cannot bound external-outage detection.

**Resolution:** Repair DNS, certificate or proxy configuration, then verify an authenticated read and a committed command before closing the incident.

**Ratings:** Effects: Major impairment of core functionality or data loss (7); Portion Affected: More than 50% (3); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 31.5; RISK 63; category 3.**

**Assumptions:** Assume a shared endpoint outage affects over half of users and severely impairs core access. The below-five-minute estimate requires the planned independent sampling to be implemented and verified; repair is assumed to take 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Break proxy routing or use an invalid test certificate. Assert that the client reports failure, makes no success claim, and never falls back to insecure HTTP.

**Traceability:** [REQ-SEC-003](srs.md#req-sec-003-transport-and-request-protection), [REQ-AVAIL-001](srs.md#req-avail-001-end-to-end-availability), [REQ-OBS-001](srs.md#req-obs-001-privacy-preserving-observability).

#### F1.2: Successful mutation response lost

**Response:** Show an unknown outcome and reload authoritative state. Retry create/activate with the same Idempotency-Key and payload within its 24-hour window. Respect If-Match for edits; do not generate a new key automatically.

**Residual effect:** Some users must reconcile a completed action. A retry must not create an extra capsule, overwrite a newer edit or reset release history.

**Detection:** Client timeout plus server trace or idempotency record shows a committed outcome. Re-read capsule or check-in status before a further command.

**Resolution:** Restore connectivity and fetch current state. Replay a supported idempotent request only within its key lifetime; resolve stale edits explicitly.

**Ratings:** Effects: Minor impairment (1); Portion Affected: Less than 2% (1); Detection: Less than 5 min (0.5); Resolution: Less than 5 min (0.5); Likelihood: More than once a month (3). **IMPACT 1; RISK 3; category 1.**

**Assumptions:** Assume fewer than 2% of users encounter a particular dropped response. Reconciliation reduces the residual effect to minor impairment; detection and recovery are each assumed below five minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Drop the response after commit. Repeat create/activate with the original key and assert one logical result. Retry an edit with its old ETag and assert that newer data is preserved.

**Traceability:** [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-FUNC-012](srs.md#req-func-012-edit-before-release), [REQ-FUNC-019](srs.md#req-func-019-perform-account-wide-check-in).

#### F1.3: API overload

**Response:** Apply documented limits and surface 429/503 with Retry-After when an HTTP response is possible. Avoid immediate retry loops. Do not display success for unconfirmed writes.

**Residual effect:** Interactive core functionality is severely impaired for many users until capacity or load recovers. Existing committed data remains authoritative.

**Detection:** Authenticated synthetic reads fail or slow down. Track per-operation latency, error rates, API saturation and worker progress separately.

**Resolution:** Reduce abusive load, repair the slow path or restart failed API processes. Confirm responsiveness under the reference load and safely reconcile timed-out writes.

**Ratings:** Effects: Major impairment of core functionality or data loss (7); Portion Affected: More than 50% (3); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 31.5; RISK 63; category 3.**

**Assumptions:** Assume a shared API bottleneck affects over half of users. Monitoring detects it below five minutes; mitigation is assumed within 5-45 minutes. This is an outage estimate, not proof of the healthy p95 target. Likelihood is an unmeasured frequency assumption.

**Planned test:** Apply the SRS load fixture and inject an API bottleneck. Verify bounded client retries, rate-limit handling, no false write success and separate visibility of background progress.

**Traceability:** [REQ-PERF-001](srs.md#req-perf-001-ordinary-api-responsiveness), [REQ-AVAIL-001](srs.md#req-avail-001-end-to-end-availability), [REQ-OBS-001](srs.md#req-obs-001-privacy-preserving-observability).

### I2: API <-> PostgreSQL

| Failure ID | Error / observed symptom | Cause | Error codes / diagnostic signals |
| --- | --- | --- | --- |
| F2.1 | Authoritative database reads/writes cannot complete; a commit result may be unknown. | Supabase outage/pause, pooler or TLS failure, or loss of cross-provider connectivity. | SQLSTATE 08001: cannot establish connection; 08006: connection failure; 57P03: cannot connect now. TLS/connect errors may have no SQLSTATE. API design: HTTP 503 SERVICE_UNAVAILABLE; an unhandled exception currently maps to HTTP 500 INTERNAL_ERROR. |
| F2.2 | A transaction is aborted or cannot obtain its required lock. | Concurrent commands acquire conflicting locks, or a long transaction exceeds a lock-wait deadline. | SQLSTATE 40P01: deadlock detected; 55P03: lock unavailable/lock timeout; 57014: query cancelled, including a statement timeout (confirm context). Roll back before a safe whole-operation retry. These are not HTTP 409 domain conflicts. |
| F2.3 | Durable writes fail or new database sessions cannot be opened. | Supabase storage/connection quota is exhausted, or local PostgreSQL disk/WAL storage fills up. | SQLSTATE 53100: disk full; 53300: too many connections. A managed quota may instead produce a provider-specific diagnostic. API design: HTTP 503 SERVICE_UNAVAILABLE; unhandled errors map to HTTP 500 INTERNAL_ERROR. |

#### F2.1: Database unavailable

**Response:** Reject affected operations without granting access or claiming success. Return SERVICE_UNAVAILABLE when possible. Treat a lost commit acknowledgment as an uncertain outcome.

**Residual effect:** Interactive and database-dependent background work stop. VM loss alone leaves Supabase data intact; destructive database loss can lose data inside the RPO window.

**Detection:** Database health checks, API connection errors and external authenticated-read failure identify the outage.

**Resolution:** Restore networking/TLS/pooler access or resume the project; use protected restore only for actual database loss. Reconcile committed outcomes and recovery records before reopening affected access.

**Ratings:** Effects: Major impairment of core functionality or data loss (7); Portion Affected: More than 50% (3); Detection: Less than 5 min (0.5); Resolution: More than 45 min (1.5); Likelihood: Multiple times a year (2). **IMPACT 42; RISK 84; category 3.**

**Assumptions:** A shared database outage affects over half of users with major impairment. Detection is assumed below five minutes; recovery may exceed 45 minutes while remaining subject to the 24-hour RTO. Likelihood is an unmeasured frequency assumption.

**Planned test:** Block remote DB access or simulate project pause around reads/commit; keep destructive tests on disposable local PostgreSQL. Assert no unauthorized content, no false success, transaction rollback where appropriate and reconciliation of uncertain commits.

**Traceability:** [REQ-REL-001](srs.md#req-rel-001-backup-and-service-recovery), [REQ-FUNC-021](srs.md#req-func-021-commit-release-atomically), [REQ-SEC-002](srs.md#req-sec-002-server-enforced-authorization).

#### F2.2: Deadlock or lock timeout

**Response:** Roll back the failed transaction. Retry only the whole safe operation with current eligibility checks and existing idempotency rules. Never continue using an aborted transaction.

**Residual effect:** A small group of users sees delayed or failed commands. Ordered locks prevent many cooperating deadlocks but cannot eliminate every database abort.

**Detection:** Database deadlock/lock-wait diagnostics and correlated API transaction failures show the contention without exposing capsule text.

**Resolution:** Release or terminate the blocking test/failed transaction, then re-read state and retry safely. Investigate recurring long transactions and lock-order violations.

**Ratings:** Effects: Minor impairment (1); Portion Affected: Less than 2% (1); Detection: Less than 5 min (0.5); Resolution: Less than 5 min (0.5); Likelihood: More than once a month (3). **IMPACT 1; RISK 3; category 1.**

**Assumptions:** Assume a localized conflict affects fewer than 2% of users and only mildly impairs the interaction after safe retry. Detection and recovery are each assumed below five minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Hold a conflicting lock and induce a transaction abort. Verify full rollback, preserved newer state and a safe retry with no duplicated activation or release.

**Traceability:** [REQ-FUNC-012](srs.md#req-func-012-edit-before-release), [REQ-FUNC-021](srs.md#req-func-021-commit-release-atomically), [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work).

#### F2.3: Database storage full

**Response:** Reject failed writes and roll back their transaction. Never acknowledge an activation, deletion or check-in before its commit. Preserve access restrictions when state is uncertain.

**Residual effect:** Core writes are unavailable for many users. Reads, workers and backup exports can also fail through the shared managed database dependency.

**Detection:** Disk/WAL capacity alerts, database write errors, failed synthetic commands and stale worker progress identify the fault.

**Resolution:** Inspect managed quotas/connections. Remove only expired/disposable synthetic data under retention rules; paid upgrades need an explicit revised decision. Validate integrity, pending work and backups after recovery.

**Ratings:** Effects: Major impairment of core functionality or data loss (7); Portion Affected: More than 50% (3); Detection: Less than 5 min (0.5); Resolution: More than 45 min (1.5); Likelihood: Less than once a year (1). **IMPACT 42; RISK 42; category 2.**

**Assumptions:** Assume shared storage exhaustion affects over half of users and severely impairs core commands. Detection is assumed below five minutes; safe repair may take more than 45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Exhaust storage on a disposable database volume. Assert failed commands do not partially commit or claim success; after capacity recovery, reconcile uncertain outcomes and pending work.

**Traceability:** [REQ-REL-001](srs.md#req-rel-001-backup-and-service-recovery), [REQ-FUNC-019](srs.md#req-func-019-perform-account-wide-check-in), [REQ-FUNC-021](srs.md#req-func-021-commit-release-atomically), [REQ-OBS-001](srs.md#req-obs-001-privacy-preserving-observability).

### I3: API / workers -> Redis

| Failure ID | Error / observed symptom | Cause | Error codes / diagnostic signals |
| --- | --- | --- | --- |
| F3.1 | A committed item remains pending because its wake-up cannot be published. | Redis is down or the producer-to-broker connection fails after the domain transaction commits. | Producer connection/timeout exception (for example kombu OperationalError wrapping the broker error). No HTTP failure is implied for the already committed command. Inspect PostgreSQL pending work and publication diagnostics. |
| F3.2 | Producer cannot confirm enqueueing and may publish a duplicate task. | Redis accepts the task, then the connection loses the publish acknowledgment. | Producer TimeoutError/connection failure. There is no protocol code proving non-delivery. Repeated task/domain IDs plus the durable database record establish whether processing is duplicate. |
| F3.3 | Broker rejects task publication. | Credential rotation/deployment supplies invalid authentication or insufficient Redis command/key permissions. | Redis authentication failure or NOPERM: command/key access denied. Retrying unchanged credentials cannot repair this. A committed domain result remains successful; repair configuration and recover durable work. |

#### F3.1: Publish unavailable after commit

**Response:** Keep the committed state and pending rows. Do not roll back or report a committed domain action as uncommitted because dispatch failed. Recovery scans republish work after broker recovery.

**Residual effect:** Background notices and eligible releases are delayed. Released content can remain readable while PostgreSQL and API are healthy. Redis-backed auth rate limits separately fail closed as documented.

**Detection:** Publish failures, broker health and increasing age of pending work reveal the lost wake-up. Monitor authentication 503s separately.

**Resolution:** Restore Redis, run recovery scans and process due work without recreating cancelled jobs. Once all services are healthy, overdue eligible releases must meet the 60-second recovery target.

**Ratings:** Effects: Some reduction of functionality (3); Portion Affected: Between 2% and 50% (2); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 9; RISK 18; category 1.**

**Assumptions:** Assume delayed workflows and auth-dependent operations affect 2-50% of users. Residual functionality is reduced; detection is below five minutes and repair is assumed within 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Fail publication after a successful activation/release commit. Verify the domain result remains committed, pending rows survive, recovery discovers them and one logical release/notice results.

**Traceability:** [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-PERF-002](srs.md#req-perf-002-release-latency), [REQ-FUNC-024](srs.md#req-func-024-create-email-and-in-app-notices).

#### F3.2: Publish acknowledgment lost

**Response:** Treat acceptance as uncertain. Permit repeated wake-ups carrying the same domain identifiers; workers re-read state and apply idempotent handlers.

**Residual effect:** Duplicate tasks consume capacity but do not produce extra logical releases or notices. A small delay can remain while redundant work is discarded.

**Detection:** Producer timeouts combined with duplicate task/domain identifiers and no-op worker outcomes indicate ambiguous publication.

**Resolution:** Restore the connection and let workers reconcile committed state. Check uniqueness constraints and discard redundant work through normal idempotent processing.

**Ratings:** Effects: Minor impairment (1); Portion Affected: Less than 2% (1); Detection: Less than 5 min (0.5); Resolution: Less than 5 min (0.5); Likelihood: Multiple times a year (2). **IMPACT 1; RISK 2; category 1.**

**Assumptions:** Assume fewer than 2% of users see minor delay after duplicate suppression. Detection and recovery are each assumed below five minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Accept publication then drop its acknowledgment and republish. Run both tasks concurrently and assert one release event and one logical notice per event-recipient-channel.

**Traceability:** [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-FUNC-021](srs.md#req-func-021-commit-release-atomically), [REQ-FUNC-024](srs.md#req-func-024-create-email-and-in-app-notices).

#### F3.3: Broker credentials or ACL rejected

**Response:** Fail publication visibly while retaining durable work. Never disable broker authentication as a workaround. Preserve database-backed domain outcomes.

**Residual effect:** Tasks from affected producers are delayed. If credentials are shared, scheduler/consumer and authentication-limit functions may also be affected.

**Detection:** Redis authentication/permission errors identify the cause; deployment checks and oldest pending work age reveal user impact.

**Resolution:** Restore valid secrets and least-required permissions, restart affected connections and run recovery scans. Verify publication and consumption using identifiers only.

**Ratings:** Effects: Some reduction of functionality (3); Portion Affected: Between 2% and 50% (2); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Less than once a year (1). **IMPACT 9; RISK 9; category 1.**

**Assumptions:** Assume an affected deployment cohort represents 2-50% of users and loses some functionality. Detection is below five minutes; configuration repair is assumed within 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Deploy wrong test credentials or deny publish permissions. Assert visible errors, no secret leakage, retained pending work and successful processing after correction.

**Traceability:** [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-SEC-004](srs.md#req-sec-004-stored-data-protection), [REQ-OBS-001](srs.md#req-obs-001-privacy-preserving-observability).

### I4: Celery Beat -> Redis

| Failure ID | Error / observed symptom | Cause | Error codes / diagnostic signals |
| --- | --- | --- | --- |
| F4.1 | Periodic evaluation and recovery scan requests stop. | Beat crashes, is paused or is omitted from a deployment. | No native error code is required: a stopped scheduler can be silent. Planned OM04: completed scan age >60 s or no successful scan; alert A03. Process liveness alone is insufficient. |
| F4.2 | Overlapping periodic scans are queued. | Two Beat processes overlap during redeployment, a pause or lease expiry. | No transport error code: both publishes may succeed. Diagnose multiple scheduler instances/lease overlap and repeated scan task IDs. PostgreSQL locking and uniqueness remain the correctness boundary. |
| F4.3 | Beat runs but periodic scan tasks do not reach workers. | Beat loses its Redis connection, authentication or publication permissions. | Broker connection/timeout exception or Redis NOPERM/authentication failure. Planned OM04 >60 s or missing completion triggers A03 even if Beat is alive. |

#### F4.1: Scheduler stopped

**Response:** Keep pending state in PostgreSQL and expose stale scheduler progress. Do not infer that absent tasks mean capsules are ineligible.

**Residual effect:** Scheduled releases, warning creation and recovery scans are delayed. Interactive access may remain available; missing warnings must still receive seven full days of grace after creation.

**Detection:** Last successful evaluation/recovery progress exceeds 60 seconds; the next one-minute monitoring sample alerts. Process health helps locate the stopped Beat.

**Resolution:** Restart one Beat, restore broker/worker health and scan due work. Process overdue eligible capsules within 60 seconds after full recovery and start delayed-warning grace at its actual commit time.

**Ratings:** Effects: Some reduction of functionality (3); Portion Affected: Between 2% and 50% (2); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 9; RISK 18; category 1.**

**Assumptions:** Assume 2-50% of users depend on a pending scheduled action during the incident. Reduced functionality is detected below five minutes; restart is assumed within 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Stop Beat across a due date and an inactivity expiry. Assert stale-progress alerts, no early release and, after restart, overdue processing plus seven full days for newly recorded warnings.

**Traceability:** [REQ-PERF-002](srs.md#req-perf-002-release-latency), [REQ-FUNC-018](srs.md#req-func-018-warn-and-grant-inactivity-grace), [REQ-OBS-001](srs.md#req-obs-001-privacy-preserving-observability).

#### F4.2: Overlapping schedulers

**Response:** Use token-checked lease renewal where configured, but rely on idempotent workers, row locks and uniqueness constraints for correctness.

**Residual effect:** Repeated scans use extra capacity and may mildly delay a small number of requests. They must not double-release capsules or create duplicate logical notices.

**Detection:** Duplicate Beat instances/scan identifiers and repeated no-op evaluations identify overlap. Track processing latency as well as lease state.

**Resolution:** Stop the unintended scheduler, confirm one deployment owner and let duplicate tasks drain safely. Do not delete pending domain rows to clear the queue.

**Ratings:** Effects: Minor impairment (1); Portion Affected: Less than 2% (1); Detection: Less than 5 min (0.5); Resolution: Less than 5 min (0.5); Likelihood: Multiple times a year (2). **IMPACT 1; RISK 2; category 1.**

**Assumptions:** Assume a short overlap causes minor impairment to fewer than 2% of users. Detection and correction are each assumed below five minutes; occasional redeploy overlap is modeled as multiple times a year. Likelihood is an unmeasured frequency assumption.

**Planned test:** Run two Beat instances, including a lease-expiry overlap. Execute duplicate scans concurrently and assert a single release and logical notification while progress remains observable.

**Traceability:** [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-FUNC-021](srs.md#req-func-021-commit-release-atomically), [REQ-AVAIL-001](srs.md#req-avail-001-end-to-end-availability).

#### F4.3: Periodic scan publication fails

**Response:** Record failed publication and alert on stale completed work. A running Beat process alone must not count as healthy background processing.

**Residual effect:** Due evaluations and recovery are delayed until publication resumes. Already released content remains readable if API/database are healthy.

**Detection:** Beat publish errors and last completed scan age expose the fault, including when the Beat process health check still passes.

**Resolution:** Repair the scheduler-to-broker path and publish a fresh recovery scan. Rebuild due work from PostgreSQL instead of assuming missed queue messages survived.

**Ratings:** Effects: Some reduction of functionality (3); Portion Affected: Between 2% and 50% (2); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 9; RISK 18; category 1.**

**Assumptions:** Assume 2-50% of users are waiting on scheduled work. Detection is below five minutes; connectivity repair is assumed within 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Block only Beat-to-Redis traffic while keeping Beat alive. Verify stale-progress detection and database-backed catch-up without duplicate release after reconnecting.

**Traceability:** [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-PERF-002](srs.md#req-perf-002-release-latency), [REQ-OBS-001](srs.md#req-obs-001-privacy-preserving-observability).

### I5: Redis -> workers

| Failure ID | Error / observed symptom | Cause | Error codes / diagnostic signals |
| --- | --- | --- | --- |
| F5.1 | Queued/background work makes no timely progress. | Workers stop consuming, or sustained arrivals exhaust worker concurrency and capacity. | No single protocol code. Diagnose worker liveness, oldest due work and queue age. Planned OM04 >60 s/no completion and OM05 overdue unreleased work feed A03; HTTP 200 from the API is not proof of worker health. |
| F5.2 | An in-flight task does not complete or acknowledge; work may be redelivered or lost. | Worker termination, host restart or OOM occurs after task receipt. | WorkerLostError may be logged by a surviving Celery parent. SIGKILL is signal 9, commonly container exit 137; confirm OOMKilled because exit 137 alone does not prove OOM. A whole-host loss may leave no final log. |
| F5.3 | Queued messages are missing after broker recovery. | Redis restarts without those messages being durably recoverable, or its queue data is lost. | Connection failure may occur during restart, but message loss has no guaranteed error code. Compare PostgreSQL pending work with completed progress; an empty Redis queue is not evidence that all work completed. |

#### F5.1: No available worker capacity

**Response:** Keep work durable and report stalled progress/backlog. Do not mark a capsule released or an email accepted merely because a task is queued.

**Residual effect:** Release, email and cleanup work is delayed. Prolonged delay can threaten release and retention deadlines even while the website is reachable.

**Detection:** Consumer count, oldest due-work age and completed evaluation/recovery timestamps reveal stalled or insufficient capacity.

**Resolution:** Restart workers or restore sufficient worker capacity on the existing topology. Drain applicable work without exceeding notification retry budgets; verify release and cleanup deadlines.

**Ratings:** Effects: Some reduction of functionality (3); Portion Affected: Between 2% and 50% (2); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 9; RISK 18; category 1.**

**Assumptions:** Assume delayed background workflows affect 2-50% of users. Detection is below five minutes; restoring adequate capacity is assumed within 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Stop consumers, then separately create a controlled backlog. Verify alerts and pending state; after recovery verify overdue release, bounded email attempts and suppression of deleted work.

**Traceability:** [REQ-PERF-002](srs.md#req-perf-002-release-latency), [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-COMP-001](srs.md#req-comp-001-bounded-retention-and-deletion-safety), [REQ-OBS-001](srs.md#req-obs-001-privacy-preserving-observability).

#### F5.2: Worker dies before acknowledgment

**Response:** Allow redelivery where supported and let PostgreSQL recovery scans rediscover unfinished work. Do not rely on acks_late alone to cover every worker-loss mode.

**Residual effect:** A small number of tasks are delayed or repeated. Logical release/notification uniqueness must hold whether the interrupted task committed or rolled back.

**Detection:** Worker-loss events, outstanding task identifiers and incomplete database work indicate interruption. Progress age catches loss without redelivery.

**Resolution:** Start a healthy consumer and run recovery scanning. Re-read domain state before processing; recover expired notification claims without exceeding reserved attempt budgets.

**Ratings:** Effects: Minor impairment (1); Portion Affected: Less than 2% (1); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 1.5; RISK 3; category 1.**

**Assumptions:** Assume an isolated worker loss affects fewer than 2% of users with minor delay. Detection is below five minutes; restart and catch-up are assumed within 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Terminate a worker before acknowledgment with redelivery enabled and then with delivery deliberately lost. Verify both paths converge through redelivery or recovery scans with no duplicate domain result.

**Traceability:** [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-FUNC-021](srs.md#req-func-021-commit-release-atomically), [REQ-FUNC-025](srs.md#req-func-025-retry-and-expose-email-failures).

#### F5.3: Redis queue lost on restart

**Response:** Recreate work from authoritative ACTIVE capsules, pending notifications and unfinished deletions in PostgreSQL. Redis must never contain the only release schedule.

**Residual effect:** Background work is delayed. Domain records survive broker loss, but the 60-second healthy release bound can be exceeded during the outage.

**Detection:** Broker restart plus stalled completed scans and rising age of due database work reveal missing tasks, even when the rebuilt queue is empty.

**Resolution:** Recover Redis and consumers, then run a database recovery scan. Revalidate current state, full inactivity grace and cancellation before dispatching work.

**Ratings:** Effects: Some reduction of functionality (3); Portion Affected: Between 2% and 50% (2); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 9; RISK 18; category 1.**

**Assumptions:** Assume 2-50% of users rely on lost queued work. Detection is below five minutes; broker restart and catch-up are assumed within 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Queue due work, erase only a disposable Redis dataset and restart. Verify reconstruction from PostgreSQL, no resurrection of cancelled jobs and overdue eligible release within 60 seconds after all services recover.

**Traceability:** [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-PERF-002](srs.md#req-perf-002-release-latency), [REQ-FUNC-018](srs.md#req-func-018-warn-and-grant-inactivity-grace).

### I6: Workers <-> PostgreSQL

| Failure ID | Error / observed symptom | Cause | Error codes / diagnostic signals |
| --- | --- | --- | --- |
| F6.1 | A candidate selected for release is no longer eligible at the locked recheck. | Check-in, edit, pause, deletion or suspension commits after the initial candidate read. | Expected worker no-op, not an HTTP error. Related API conflicts are HTTP 409 CAPSULE_NOT_ACTIVE or ACTIVATION_STALE, and HTTP 412 VERSION_MISMATCH where applicable. These codes are not emitted by worker evaluation. |
| F6.2 | Release transaction fails; the capsule/event/notices must not partially commit. | Worker death or a database connection failure interrupts the release transaction before commit. | Connection failure may report SQLSTATE 08006; process death may emit no database error. Rollback leaves no committed release. A lost commit acknowledgment requires reconciliation of the unique ReleaseEvent before retry. |
| F6.3 | Release is committed, but task completion or email dispatch is delayed. | Worker crashes after database commit and before acknowledgment or relay publication. | No mandatory error code. A worker-loss diagnostic may exist, but the committed ReleaseEvent and pending notices determine recovery. Reprocessing an already released capsule is a no-op, not a new release error. |

#### F6.1: Eligibility changes during evaluation

**Response:** Lock relevant accounts in UUID order, then capsule/dependent rows. Re-read membership, activation and current predicates under locks before committing. If check-in wins, another ANY predicate may still permit release.

**Residual effect:** Conflicting work may wait or be discarded. With the planned guards, stale reads do not cause early release or resurrect deleted access; a guard defect would be a severe confidentiality failure outside the residual score.

**Detection:** Correlate transaction-order audit metadata with rejected/no-op evaluations. Invariant checks must detect release contrary to the serialized state without storing message text.

**Resolution:** Re-evaluate from committed state. If an invariant violation is detected, block affected access and investigate; already disclosed content cannot be recalled.

**Ratings:** Effects: Minor impairment (1); Portion Affected: Less than 2% (1); Detection: Less than 5 min (0.5); Resolution: Less than 5 min (0.5); Likelihood: More than once a month (3). **IMPACT 1; RISK 3; category 1.**

**Assumptions:** Assume localized contention affects fewer than 2% of users with minor waiting after the guards work. Detection and convergence are each assumed below five minutes; this score does not claim the guards have been tested. Likelihood is an unmeasured frequency assumption.

**Planned test:** Race evaluation with check-in, pause, edit, deletion and suspension in both commit orders. Assert SRS race outcomes, current-activation checks and no unintended release, including DATE OR INACTIVITY behavior.

**Traceability:** [REQ-FUNC-019](srs.md#req-func-019-perform-account-wide-check-in), [REQ-FUNC-020](srs.md#req-func-020-combine-selected-conditions), [REQ-FUNC-021](srs.md#req-func-021-commit-release-atomically), [REQ-FUNC-027](srs.md#req-func-027-suspend-and-restore-accounts).

#### F6.2: Release transaction interrupted

**Response:** Roll back the complete transaction. Keep capsule state, unique release event and notifications atomic. Perform SMTP I/O only outside the committed domain transaction.

**Residual effect:** The affected capsule remains unreleased until safe reevaluation. There must be no readable half-release or notice for an uncommitted event.

**Detection:** Transaction-abort diagnostics, worker loss and pending eligible capsule age identify the incomplete operation.

**Resolution:** Restore worker/database health and rerun evaluation from committed state. Confirm no partial release/notification rows remain before accepting the recovered outcome.

**Ratings:** Effects: Some reduction of functionality (3); Portion Affected: Less than 2% (1); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 4.5; RISK 9; category 1.**

**Assumptions:** Assume an isolated interrupted transaction affects fewer than 2% of users, reducing functionality for those users. Detection is below five minutes; safe recovery is assumed within 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Inject failure between each release write and before commit. Assert all-or-nothing state, no premature content access or SMTP send and one logical release after recovery.

**Traceability:** [REQ-FUNC-021](srs.md#req-func-021-commit-release-atomically), [REQ-FUNC-024](srs.md#req-func-024-create-email-and-in-app-notices), [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work).

#### F6.3: Release committed before worker crash

**Response:** Preserve the committed release and outbox rows. Repeated evaluation re-reads RELEASED and does no new release; recovery scans dispatch pending notification work.

**Residual effect:** Content remains released and readable for eligible recipients. A few users may see delayed email or repeated harmless background work.

**Detection:** Committed release/outbox records combined with worker loss and pending notification age distinguish completed domain work from unfinished relay.

**Resolution:** Recover workers and relay the existing pending notice. Respect logical uniqueness and claim/attempt budgets rather than inserting a new release or notice.

**Ratings:** Effects: Minor impairment (1); Portion Affected: Less than 2% (1); Detection: Less than 5 min (0.5); Resolution: Less than 5 min (0.5); Likelihood: Multiple times a year (2). **IMPACT 1; RISK 2; category 1.**

**Assumptions:** Assume fewer than 2% of users see minor notification delay. Detection and recovery are each assumed below five minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Kill the worker immediately after commit and before relay/acknowledgment. Replay evaluation and run recovery scans; assert one release event, one logical notice and preserved original release timestamp.

**Traceability:** [REQ-FUNC-021](srs.md#req-func-021-commit-release-atomically), [REQ-FUNC-024](srs.md#req-func-024-create-email-and-in-app-notices), [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work).

### I7: Workers -> SMTP

| Failure ID | Error / observed symptom | Cause | Error codes / diagnostic signals |
| --- | --- | --- | --- |
| F7.1 | An email attempt is temporarily unsuccessful. | SMTP connection/STARTTLS fails, or the provider temporarily rejects/throttles the attempt. | SMTP 421: service unavailable; 450: temporarily unavailable mailbox; 451: processing error; 452: insufficient storage. No reply exists on connect/TLS timeout. Current EmailAttempt.error_code stores an exception class for transient failures, not necessarily the numeric SMTP reply. |
| F7.2 | SMTP permanently rejects an email attempt. | Recipient mailbox/address or account-wide sender/activation policy is rejected. | SMTP 550: mailbox unavailable/access or policy rejection; 554: transaction failed. Current transport stores "smtp NNN" for SMTPResponseException 5xx, or "recipients refused" for SMTPRecipientsRefused. Notification becomes FAILED; stop that automatic retry cycle. |
| F7.3 | SMTP acceptance cannot be confirmed in the durable attempt record. | Connection fails after possible SMTP acceptance, or the relay crashes before saving the result. | A received final SMTP 250 confirms acceptance only. With no final reply, acceptance is unknown. A caught timeout records its exception class with outcome FAILED; an expired in-flight claim records outcome UNKNOWN and error_code LEASE_EXPIRED. Duplicate transport remains possible. |

#### F7.1: Temporary SMTP failure

**Response:** Record the failed reserved attempt and schedule the next fixed slot. Allow at most five attempts: initially, then approximately 5 minutes, 30 minutes, 2 hours and 24 hours from the first attempt.

**Residual effect:** Notices are delayed or ultimately fail. Eligible released content remains readable; verification, invitations and approval coordination may still be impaired for email-dependent users.

**Detection:** SMTP attempt errors, oldest pending notice age and failed-email counts expose delivery trouble separately from release processing health.

**Resolution:** Restore SMTP connectivity and use the remaining scheduled slots without bursting missed attempts. Expose exhausted cycles for an audited, deduplicated administrator retry.

**Ratings:** Effects: Some reduction of functionality (3); Portion Affected: Between 2% and 50% (2); Detection: Less than 5 min (0.5); Resolution: More than 45 min (1.5); Likelihood: More than once a month (3). **IMPACT 12; RISK 36; category 2.**

**Assumptions:** Assume email-dependent workflows affect 2-50% of users. Reduced functionality is detected below five minutes; transport recovery or the next successful slot may take more than 45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Return SMTP 4xx responses and later recover. Verify five-attempt maximum, fixed-slot behavior, obsolete-work suppression and continued authorized reading of released content.

**Traceability:** [REQ-FUNC-024](srs.md#req-func-024-create-email-and-in-app-notices), [REQ-FUNC-025](srs.md#req-func-025-retry-and-expose-email-failures), [REQ-AVAIL-001](srs.md#req-avail-001-end-to-end-availability).

#### F7.2: Permanent SMTP rejection

**Response:** Mark the notification FAILED when appropriate, stop that automatic cycle and show the failure to authorized operators. Never undo release or include capsule text in diagnostic logs.

**Residual effect:** A recipient or wider email-dependent cohort receives no mail. In-app status remains available, but verification/recovery and invitation workflows may be blocked.

**Detection:** Permanent SMTP result and failed-notification status identify the failed recipient without exposing raw email bodies or secrets.

**Resolution:** Resolve the transport or participant configuration through supported operations. An administrator may start a fresh audited bounded retry cycle; changing an account email is outside this MVP.

**Ratings:** Effects: Some reduction of functionality (3); Portion Affected: Between 2% and 50% (2); Detection: Less than 5 min (0.5); Resolution: More than 45 min (1.5); Likelihood: Multiple times a year (2). **IMPACT 12; RISK 24; category 2.**

**Assumptions:** An individual rejection may affect fewer than 2%; this revised row assumes 2-50% for an account-wide sender rejection affecting email-dependent users. Functionality is reduced, detection is below five minutes and resolution may exceed 45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Reject one recipient, then simulate a disabled/unverified sender. Assert visible failure, no retry storm, unchanged release/access and one audited retry cycle after correction.

**Traceability:** [REQ-FUNC-024](srs.md#req-func-024-create-email-and-in-app-notices), [REQ-FUNC-025](srs.md#req-func-025-retry-and-expose-email-failures), [REQ-FUNC-030](srs.md#req-func-030-explain-current-status-and-history).

#### F7.3: SMTP outcome ambiguous

**Response:** Consume the reserved attempt, retain uncertainty and apply bounded retry/expired-claim recovery. Do not claim inbox delivery or promise exactly-once email.

**Residual effect:** A recipient may receive a duplicate generic email. The logical notice and capsule release remain unique; an already-started send cannot be recalled after deletion.

**Detection:** SMTP timeout or expired claim plus attempt metadata shows an unknown transport outcome. Database status alone cannot prove whether the recipient got mail.

**Resolution:** Recover the claim using its token and expiry rules, then use only remaining attempt slots. Recheck applicability immediately before another send.

**Ratings:** Effects: Minor impairment (1); Portion Affected: Less than 2% (1); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 1.5; RISK 3; category 1.**

**Assumptions:** Assume fewer than 2% of users see a duplicate notice with minor impairment. Detection is below five minutes; claim recovery/next retry is assumed within 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Accept an email then drop the SMTP response or kill the relay before recording acceptance. Verify possible duplicate transport, one logical notice, bounded attempts and no duplicate release.

**Traceability:** [REQ-FUNC-025](srs.md#req-func-025-retry-and-expose-email-failures), [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-FUNC-014](srs.md#req-func-014-delete-an-owned-capsule).

### I8: PostgreSQL <-> off-host backup

| Failure ID | Error / observed symptom | Cause | Error codes / diagnostic signals |
| --- | --- | --- | --- |
| F8.1 | No usable off-host recovery point is available within the 24-hour RPO. | Backup/export, upload, credentials, capacity or retention fails or removes the last usable snapshot. | No universal backup code. Record a nonzero backup/upload exit and its safe diagnostic. Planned OM09 >24 h or unknown recovery point triggers A06. An upload success or local backup heartbeat alone does not prove off-host restorability. |
| F8.2 | The selected backup cannot be verified, decrypted or restored. | Snapshot is corrupt/incomplete or the required protected key is unavailable. | No universal restore code. A nonzero decrypt/gzip/restore exit or failed integrity check is evidence of the failed stage. The process exit code alone cannot distinguish key loss from corruption; use sanitized stage diagnostics and a restore drill. |
| F8.3 | Restore preflight cannot establish safe content/access/release state. | Snapshot predates protected changes, or independent recovery evidence/coverage is incomplete. | No native code proves evidence coverage. Keep the restore gate closed; API maintenance uses HTTP 503 SERVICE_UNAVAILABLE. Planned OM10 gate/coverage failure triggers A07. A successful reconciliation process exit alone cannot prove complete evidence. |

#### F8.1: Usable backup overdue

**Response:** Alert on recovery-point age and repair the backup path. Keep the currently healthy service available, but report RPO exposure. Do not treat a local-only copy as an off-host backup.

**Residual effect:** Current users may see no immediate interruption, but a later destructive database loss can cause major data loss beyond the accepted RPO for over half of users.

**Detection:** Track successful usable off-host recovery-point age and job/upload failures. The target is an alert by the next one-minute sample after age exceeds 24 hours. Host/provider signals are planned; D-01 prevents claiming complete independent demo detection.

**Resolution:** Repair backup credentials, storage or capacity and create and verify a fresh encrypted off-host snapshot. A later successful backup does not erase an earlier RPO breach.

**Ratings:** Effects: Major impairment of core functionality or data loss (7); Portion Affected: More than 50% (3); Detection: Less than 5 min (0.5); Resolution: More than 45 min (1.5); Likelihood: Multiple times a year (2). **IMPACT 42; RISK 84; category 3.**

**Assumptions:** Score the conditional database-loss consequence as major impairment/data loss for over half of users, rather than zero for a latent protection gap. Detection is within five minutes after the age threshold; repair may exceed 45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Fail the backup upload until age exceeds 24 hours. Verify the alert, missing-sample handling and a newly usable off-host recovery point after repair; measure its actual age.

**Traceability:** [REQ-REL-001](srs.md#req-rel-001-backup-and-service-recovery), [REQ-OBS-001](srs.md#req-obs-001-privacy-preserving-observability).

#### F8.2: Backup unusable or key unavailable

**Response:** Do not reopen service using unverified state. Try another verified retained snapshot and available key; measure its recovery-point age and reconcile protected recovery records.

**Residual effect:** Database-loss recovery may exceed 24 hours or lose more than 24 hours of data. If no usable snapshot/key exists, permanent content loss is possible for most users.

**Detection:** Restore drills, integrity checks and decryption failures reveal unusable recovery points. A successful upload alone does not establish restorability.

**Resolution:** Recover the correct protected key or select a verified alternative backup. Restore and reconcile while public access/evaluation remain disabled; declare actual RPO/RTO breaches if targets cannot be met.

**Ratings:** Effects: Major impairment of core functionality or data loss (7); Portion Affected: More than 50% (3); Detection: Between 5 min and 15 min (1); Resolution: More than 45 min (1.5); Likelihood: Less than once a year (1). **IMPACT 52.5; RISK 52.5; category 2.**

**Assumptions:** Assume a restoration failure affects over half of users with major impairment or data loss. A restore drill is assumed to detect the fault in 5-15 minutes after starting; resolution exceeds 45 minutes. Dormant time before the drill is not included in that band. Likelihood is an unmeasured frequency assumption.

**Planned test:** Corrupt a disposable snapshot and separately withhold its test key. Verify both are rejected, attempt a verified alternative, time the full restore and measure the selected recovery-point age.

**Traceability:** [REQ-REL-001](srs.md#req-rel-001-backup-and-service-recovery), [REQ-SEC-004](srs.md#req-sec-004-stored-data-protection).

#### F8.3: Restored snapshot conflicts with recovery evidence

**Response:** Keep public access and evaluation disabled during reconciliation. Apply deletion/access-removal and release records idempotently. If coverage cannot be established, deny affected records rather than invent state.

**Residual effect:** Affected content stays unavailable until reconciliation is safe. Planned gating prevents resurrection and repeated release, but unresolved coverage can extend the outage; previously disclosed content cannot be recalled.

**Detection:** Restore preflight compares snapshots with protected recovery records and the independent coverage watermark. Missing markers or inconsistent release/grant state block reopening.

**Resolution:** Obtain independent recovery evidence, reconcile removed grants/deletions and preserve known release identity/timestamp. Keep uncertain records blocked; do not reconstruct missing text or replay releases as new work.

**Ratings:** Effects: Major impairment of core functionality or data loss (7); Portion Affected: More than 50% (3); Detection: Between 5 min and 15 min (1); Resolution: More than 45 min (1.5); Likelihood: Less than once a year (1). **IMPACT 52.5; RISK 52.5; category 2.**

**Assumptions:** Assume a restore conflict can block core access for over half of users, giving major impairment even with fail-closed protection. Detection is assumed within 5-15 minutes of restore preflight; safe reconciliation may exceed 45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Restore a snapshot from before deletion, grant removal and release. Repeat reconciliation and assert no restored access, no repeated logical release and denial when evidence publication or coverage is incomplete.

**Traceability:** [REQ-REL-001](srs.md#req-rel-001-backup-and-service-recovery), [REQ-FUNC-014](srs.md#req-func-014-delete-an-owned-capsule), [REQ-FUNC-023](srs.md#req-func-023-manage-invitation-dismissal-and-access-removal), [REQ-FUNC-028](srs.md#req-func-028-delete-an-account).

## 6. Interaction analysis conclusions

The highest residual RISK is the maximum of the three scenario scores for each interaction. It is an ordinal prioritization aid, not a combined probability or a sum of correlated failures. The workbook links this summary to all three current scores and shows Unavailable if any is missing. All conclusions assume the planned safeguards; all 24 fault-injection scenarios remain untested in this model.

| Interaction | Failure IDs | Highest residual RISK | Analysis conclusion | Key safeguards | Next validation |
| --- | --- | --- | --- | --- | --- |
| I1 | F1.1-F1.3 | 63 (high) | Endpoint outage and overload stop interactive access; a lost response leaves a write outcome unknown. | Independent authenticated public-path checks, bounded retries, authoritative reread and preserved idempotency keys. | Close D-01 and inject routing/load/response-loss faults. Prove no false success or duplicate command. |
| I2 | F2.1-F2.3 | 84 (high) | The database is the shared authority; its outage or exhausted quota blocks both commands and dependent jobs. | Fail closed, short atomic transactions, ordered locks and safe recovery of uncertain commits. | Exercise DB outage, lock contention and quota exhaustion. Confirm rollback and measure recovery against RPO/RTO. |
| I3 | F3.1-F3.3 | 18 (low) | A broker failure can delay committed work; an uncertain publish can duplicate wake-ups. | Keep durable pending work in PostgreSQL and make publication/processing repeatable. | Inject post-commit publish failure, lost acknowledgment and ACL rejection. Recover every pending item once logically. |
| I4 | F4.1-F4.3 | 18 (low) | Silent or overlapping scheduling can delay scans or duplicate their requests. | Operate one Beat, monitor completed progress and enforce correctness in PostgreSQL. | Stop/overlap Beat and block publication. Verify A03 and completion of overdue scans after recovery. |
| I5 | F5.1-F5.3 | 18 (low) | Lost capacity, worker death or queue loss delays work; broker delivery alone cannot guarantee completion. | Reconcile durable work, recover claims and keep processing idempotent. | Kill a worker, create backlog and restart Redis. Verify full traversal, no lost work and no repeated logical result. |
| I6 | F6.1-F6.3 | 9 (low) | Concurrent state changes and crashes threaten release atomicity; low residual scores depend on the safeguards working. | Recheck eligibility under ordered locks and atomically persist capsule state, ReleaseEvent and notices. | Test both race orders and crashes before/after commit. Prove no early release, partial commit or duplicate release/notice. |
| I7 | F7.1-F7.3 | 36 (medium) | Email may be delayed, permanently rejected or duplicated after an ambiguous send; release remains committed. | Use durable claims, five bounded attempt slots and visible FAILED status. Separate SMTP acceptance from delivery. | Inject temporary/permanent rejection and lost acceptance. Verify retry budget, in-app state and no promise of exactly-once email. |
| I8 | F8.1-F8.3 | 84 (high) | Backup age, unusable keys/snapshots and incomplete recovery evidence threaten data recovery and safe reopening. | Verify encrypted off-host snapshots, run restore drills and reconcile protected changes behind a closed gate. | Verify an initial and recurring restore drill, measure RPO/RTO and prove deleted access is not restored. |

Shared dependencies dominate the remaining risk: I1, I2 and I8 contain high-category scenarios. The single OCI backend failure boundary can interrupt I1 and I3-I8 together; Supabase loss interrupts I2 and I6, while its committed data survives VM loss. Low residual scores for I3-I6 depend on durable reconciliation and transaction safeguards that still need the listed fault-injection evidence. I7 needs separate delivery reporting and bounded retries. I8's rare but severe restore failures remain relevant even where their ordinal category is medium. These conclusions do not establish the availability, release-latency or RPO/RTO targets.

## 7. Validation and future fault-injection work

The Monitoring & Alerting revision adds threshold/runbook references and a planned D-01 closure path without changing I1-I8, F1.1-F8.3, ratings or the RMA workbook. Earlier workbook/CID validation records below apply to their recorded artifacts; they do not validate the new monitoring implementation or close D-01.

The initial single-host artifact review on 2026-12-03 confirmed eight matching interaction IDs, exactly three distinct failures per interaction, 24 complete workbook rows, six dropdown ranges and unchanged weighting values and styles. All 72 impact, risk and category results matched an independent calculation, including after recalculation of a disposable copy in LibreOffice. Input-change, missing-input and valid-zero checks passed in the authoring engine, and starting ratings were restored. All 100 local links/anchors checked across this document and the README resolved. The PNG, all narrative/rating rows and the three worksheets were visually reviewed. The inherited Cambria/Calibri theme was retained; authored worksheet cells use Calibri. These checks validate the model artifacts only.

Execute future fault injection in a disposable environment. Use the test attached to every failure ID and the SRS [outage/recovery](srs.md#sc-17-outages-and-recovery), [atomicity/races](srs.md#sc-11-atomicity-and-concurrent-actions), [notification](srs.md#sc-13-notifications-and-retries), [restore/retention](srs.md#sc-15-deletion-retention-and-restoration) and [observability](srs.md#sc-16-audit-and-observability) scenarios. Record detection time, time to safe recovery, pending-work age, affected cohort, release/notice uniqueness and content-access outcome. Trace IDs and opaque metadata must suffice without message text, passwords, tokens or raw email bodies.

A prevented fault needs positive evidence: no early/unauthorized release, no lost committed pending work, no resurrection of removed access, and no duplicated logical release/notice. Recheck both commit orders for state races. SMTP acceptance alone proves neither inbox delivery nor reading. Reassess the estimated ratings when measurements exist; application scenario statuses remain Planned until evidence is collected.

### Deployment-baseline revision

The distributed revision retains I1-I8 and all 24 failure IDs. F1.1 includes DNS, Vercel quota/rewrite and cross-provider TLS; F2.1/F2.3 include Supabase pause, pooler/network and quotas; I8 distinguishes VM rebuild from database restore. F7.2 increases Portion Affected to 2-50% for account-wide sender rejection, changing impact/risk/category from 6/12/1 to 12/24/2. Other ordinal estimates are retained without new measurements. Detection bands require full planned controls, not D-01-limited demo monitoring. The original artifact-review paragraph is historical; revision checks are recorded after regeneration.

Revision artifact checks on 2026-12-03 passed: all 72 saved impact/risk/category values matched independent calculations and these Markdown ratings. Changing F7.2's population back to the original band changed risk to 12 while F1.1 stayed unchanged; the revised band was restored and saved risk 24 was verified after reimport. Original tabs, styles, formulas, tables, named ranges, six dropdown ranges, weights, merges and freeze panes were preserved. Changed narratives/notes and the updated CID were rendered and visually inspected. Native Excel/LibreOffice recalculation was not rerun for this revision; authoring-engine recalculation and saved-cache checks are artifact evidence only, not fault-injection or deployed detection evidence.

### Error/cause and conclusions revision (2026-12-15)

Separated observed errors and initiating causes for all 24 scenarios, documented protocol/API/attempt diagnostics and added conclusions for all eight interactions in this document and the workbook. Scoring inputs, weights, formulas and categories are retained. This revision adds artifact checks only; it adds no application fault-injection or deployment evidence.

Revision artifact checks passed: 24 populated error/cause/code rows, eight matching interaction conclusions, 72 independently recomputed impact/risk/category values, and 16 saved summary values. Original scoring formulas/inputs, weights, six dropdowns, tables, named ranges, theme, merges and freeze panes were retained. Changed-input and missing-input propagation passed, with original inputs restored; saved-file reimport, formula/schema checks, 94 local links/anchors and rendered changed views were checked. Source hyperlinks were verified. The style checker reports only the original Cambria theme heading alongside Calibri body text, also present in the source template; that theme was preserved. Native Excel/LibreOffice recalculation and application fault injection were not run for this revision.
