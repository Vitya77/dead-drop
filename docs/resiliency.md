# Dead Drop: Resiliency Model

Baseline: 2026-12-03. This design covers the current text-only course MVP on one Docker Compose host: **8 logical interactions and 24 failure scenarios**. Ratings describe residual impact with planned safeguards. Frequency, affected population and recovery times are explicit design assumptions. Application fault-injection tests have not been executed.

## 1. Deliverables and source baseline

- [RMA workbook](../outputs/dead-drop-resiliency-20261203/dead-drop-rma.xlsx): populated copy of the supplied RMA-Workbook.xlsx v4.1 template.
- [CID image](assets/resiliency-cid.png) and [Graphviz rendering source](diagrams/resiliency-cid.dot). The Mermaid below models the same nodes, routes and IDs. Rebuild the PNG with `rtk proxy dot -Tpng -Gdpi=150 docs/diagrams/resiliency-cid.dot -o docs/assets/resiliency-cid.png`.
- Source baseline: [SRS](srs.md), [architecture](architecture.md), [concurrency patterns](concurrency.md), [data and recovery model](data-model.md), and [API errors](error-handling.md). Template examples are not requirements for Dead Drop.

## 2. Component Interaction Diagram

![Dead Drop Component Interaction Diagram](assets/resiliency-cid.png)

```mermaid
flowchart TB
    browser["Browser: owner / recipient / approver / admin"]
    subgraph host["Single Docker Compose host: shared failure boundary"]
        proxy["Reverse proxy: TLS and routing"]
        next["Next.js: UI serving"]
        api["Django API: authorization and domain commands"]
        db[("PostgreSQL: authoritative state and pending work")]
        beat["One Celery Beat: 30-second scan requests"]
        redis[("Redis: identifier-only task broker")]
        workers["Celery workers: evaluation / relay / cleanup"]
        backup["Backup / restore process: reconcile before reopening"]
        proxy -.->|"UI: context only"| next
        proxy -->|"I1 continuation: /api/v1"| api
        api <-->|"I2: reads / atomic commands"| db
        api -->|"I3: publish wake-ups"| redis
        workers -->|"I3: publish wake-ups"| redis
        beat -->|"I4: publish scan requests"| redis
        redis -->|"I5: consume tasks"| workers
        workers <-->|"I6: evaluate / claim / commit"| db
        db <-->|"I8: snapshot / restore"| backup
    end
    smtp["SMTP service: generic notices; Mailpit for demo"]
    offhost[("Independent off-host storage: encrypted backups and protected recovery evidence")]
    browser -->|"I1: HTTPS requests / responses"| proxy
    workers -->|"I7: SMTP transport"| smtp
    backup <-->|"I8: backup / restore / reconcile"| offhost
```

IDs identify logical dependency interactions, not individual API endpoints or user clicks. I1 combines browser, TLS and reverse-proxy routing to the API. I3 groups publication by API and worker producers; I5 separately covers consumption. I8 is the operational backup/restore and recovery-evidence path, not direct database replication or an atomic cross-store transaction. The unnumbered UI edge provides context. Next.js UI-serving failures and independent recovery-evidence publication failures are not separately scored. Mailpit substitutes for deployed SMTP in the demo; it does not establish external deliverability.

The host, database, disk and time source are shared failure boundaries. A host outage can interrupt several interactions together; these rows are not independent probabilities and their scores must not be summed. Encrypted off-host backups provide recovery, with no live replica or automatic multi-host failover. Server-clock faults remain a dependency assumption from the SRS and are not an additional scored interaction.

## 3. Interaction inventory

| ID | Component / Dependency Interaction | Interaction Description | Failure IDs |
| --- | --- | --- | --- |
| I1 | Browser -> API | Authenticated HTTPS requests through the reverse proxy. The API owns authorization and state changes. This logical interaction includes the network, TLS and proxy path. | F1.1, F1.2, F1.3 |
| I2 | API <-> PostgreSQL | Authoritative account, capsule and session reads and transactional commands. PostgreSQL commit determines whether a change succeeded. | F2.1, F2.2, F2.3 |
| I3 | API / workers -> Redis | Publish identifier-only task wake-ups, normally after database commit. Durable pending work stays in PostgreSQL; Redis acceptance does not determine domain success. | F3.1, F3.2, F3.3 |
| I4 | Celery Beat -> Redis | The single scheduler requests evaluation and database-backed recovery scans every 30 seconds. The best-effort lease reduces duplicate scheduling but is not the correctness boundary. | F4.1, F4.2, F4.3 |
| I5 | Redis -> workers | Workers consume repeatable Celery tasks containing identifiers. Delivery may be repeated or lost; durable scans and idempotent processing recover domain work. | F5.1, F5.2, F5.3 |
| I6 | Workers <-> PostgreSQL | Workers claim durable work and atomically evaluate current eligibility, commit release and logical notices, or clean up data using shared Django rules. | F6.1, F6.2, F6.3 |
| I7 | Workers -> SMTP | Send generic notices outside domain transactions after a durable claim. SMTP acceptance is transport status, not proof of inbox delivery, reading or capsule release. | F7.1, F7.2, F7.3 |
| I8 | PostgreSQL <-> off-host backup | The backup/restore process exchanges encrypted snapshots with independent storage and reconciles protected recovery records before reopening access. The arrow is an operational path, not PostgreSQL replication. | F8.1, F8.2, F8.3 |

## 4. Rating method and assumptions

The workbook retains the supplied Effects, Portion Affected, Detection, Resolution and Likelihood choices and weights. Testing is a status field, not an extra risk multiplier. All 24 rows use **No - This is not tested today but a test could be developed.** Planned tests below are proposals, not passed results.

- **Effects** describes remaining user-visible impairment after the planned response. A prevented stale-state release can have low residual impact without proving the prevention works; its unmitigated confidentiality consequence remains stated. Backup protection gaps include conditional data loss on a later host failure so latent risk is not scored as harmless.
- **Portion Affected** uses all service users as the denominator. Fewer than 2% assumes an isolated request/task/recipient; 2-50% assumes a cohort awaiting background/email work; more than 50% assumes a shared core dependency or broad restore gate. There is no measured usage distribution. A wider actual cohort requires rerating.
- **Detection** runs from the observable fault or configured alert threshold to detection. One-minute monitoring is assumed operational, with external HTTPS checks capable of detecting host loss. For F8.1, the clock starts at the backup-age threshold; it does not promise detection of every failed backup job within five minutes. For F8.2, 5-15 minutes starts when a restore drill attempts the snapshot, and does not bound dormant corruption before that drill. Drill cadence is not established by this model.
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
| RPO ≤ 24 hours; RTO ≤ 24 hours | Daily usable encrypted off-host recovery points and a timed restore of the complete service. A single-host design can still lose data inside the RPO window. |
| Inactivity grace = seven elapsed days | Starts when the warning is durably created, including after an outage. SMTP failure does not shorten or extend it. |

These are SRS targets, not observed results. The workbook's broad timing bands do not replace them.

## 5. Failure model

Workbook column A contains the interaction ID. Column C starts with the unique failure ID. Effects, population, detection, resolution and likelihood below use the same categorical values as the workbook.

### I1: Browser -> API

#### F1.1: HTTPS endpoint unavailable

**Failure:** DNS, TLS or reverse-proxy failure prevents the browser from reaching the API.

**Response:** Show service unavailable without claiming a save or check-in succeeded. Preserve the current form in memory. Never bypass TLS or access checks.

**Residual effect:** Interactive reads and commands are unavailable. Background release may continue if the host and workers remain healthy.

**Detection:** External HTTPS synthetic read fails. Correlate DNS/TLS/proxy checks with API reachability without logging credentials.

**Resolution:** Repair DNS, certificate or proxy configuration, then verify an authenticated read and a committed command before closing the incident.

**Ratings:** Effects: Major impairment of core functionality or data loss (7); Portion Affected: More than 50% (3); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 31.5; RISK 63; category 3.**

**Assumptions:** Assume a shared endpoint outage affects over half of users and severely impairs core access. External one-minute sampling detects it within five minutes; repair is assumed to take 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Break proxy routing or use an invalid test certificate. Assert that the client reports failure, makes no success claim, and never falls back to insecure HTTP.

**Traceability:** [REQ-SEC-003](srs.md#req-sec-003-transport-and-request-protection), [REQ-AVAIL-001](srs.md#req-avail-001-end-to-end-availability), [REQ-OBS-001](srs.md#req-obs-001-privacy-preserving-observability).

#### F1.2: Successful mutation response lost

**Failure:** The API commits a create, activation, edit or check-in, but the network drops its response. The browser cannot tell whether the operation completed.

**Response:** Show an unknown outcome and reload authoritative state. Retry create/activate with the same Idempotency-Key and payload within its 24-hour window. Respect If-Match for edits; do not generate a new key automatically.

**Residual effect:** Some users must reconcile a completed action. A retry must not create an extra capsule, overwrite a newer edit or reset release history.

**Detection:** Client timeout plus server trace or idempotency record shows a committed outcome. Re-read capsule or check-in status before a further command.

**Resolution:** Restore connectivity and fetch current state. Replay a supported idempotent request only within its key lifetime; resolve stale edits explicitly.

**Ratings:** Effects: Minor impairment (1); Portion Affected: Less than 2% (1); Detection: Less than 5 min (0.5); Resolution: Less than 5 min (0.5); Likelihood: More than once a month (3). **IMPACT 1; RISK 3; category 1.**

**Assumptions:** Assume fewer than 2% of users encounter a particular dropped response. Reconciliation reduces the residual effect to minor impairment; detection and recovery are each assumed below five minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Drop the response after commit. Repeat create/activate with the original key and assert one logical result. Retry an edit with its old ETag and assert that newer data is preserved.

**Traceability:** [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-FUNC-012](srs.md#req-func-012-edit-before-release), [REQ-FUNC-019](srs.md#req-func-019-perform-account-wide-check-in).

#### F1.3: API overload

**Failure:** Request volume or slow handlers exhaust API capacity, producing timeouts, rate limits or unavailable responses.

**Response:** Apply documented limits and surface 429/503 with Retry-After when an HTTP response is possible. Avoid immediate retry loops. Do not display success for unconfirmed writes.

**Residual effect:** Interactive core functionality is severely impaired for many users until capacity or load recovers. Existing committed data remains authoritative.

**Detection:** Authenticated synthetic reads fail or slow down. Track per-operation latency, error rates, API saturation and worker progress separately.

**Resolution:** Reduce abusive load, repair the slow path or restart failed API processes. Confirm responsiveness under the reference load and safely reconcile timed-out writes.

**Ratings:** Effects: Major impairment of core functionality or data loss (7); Portion Affected: More than 50% (3); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 31.5; RISK 63; category 3.**

**Assumptions:** Assume a shared API bottleneck affects over half of users. Monitoring detects it below five minutes; mitigation is assumed within 5-45 minutes. This is an outage estimate, not proof of the healthy p95 target. Likelihood is an unmeasured frequency assumption.

**Planned test:** Apply the SRS load fixture and inject an API bottleneck. Verify bounded client retries, rate-limit handling, no false write success and separate visibility of background progress.

**Traceability:** [REQ-PERF-001](srs.md#req-perf-001-ordinary-api-responsiveness), [REQ-AVAIL-001](srs.md#req-avail-001-end-to-end-availability), [REQ-OBS-001](srs.md#req-obs-001-privacy-preserving-observability).

### I2: API <-> PostgreSQL

#### F2.1: Database unavailable

**Failure:** PostgreSQL stops or the API loses its database connection, preventing authoritative reads and writes.

**Response:** Reject affected operations without granting access or claiming success. Return SERVICE_UNAVAILABLE when possible. Treat a lost commit acknowledgment as an uncertain outcome.

**Residual effect:** Most interactive functionality is unavailable. On the shared host/database, background processing may also stop. Recovery can lose data inside the declared RPO window after destructive failure.

**Detection:** Database health checks, API connection errors and external authenticated-read failure identify the outage.

**Resolution:** Restore database connectivity or execute the protected restore procedure. Reconcile committed outcomes and recovery records before reopening affected access.

**Ratings:** Effects: Major impairment of core functionality or data loss (7); Portion Affected: More than 50% (3); Detection: Less than 5 min (0.5); Resolution: More than 45 min (1.5); Likelihood: Multiple times a year (2). **IMPACT 42; RISK 84; category 3.**

**Assumptions:** A shared database outage affects over half of users with major impairment. Detection is assumed below five minutes; recovery may exceed 45 minutes while remaining subject to the 24-hour RTO. Likelihood is an unmeasured frequency assumption.

**Planned test:** Stop PostgreSQL during reads and before/after a command commit. Assert no unauthorized content, no false success, transaction rollback where appropriate and reconciliation of uncertain commits.

**Traceability:** [REQ-REL-001](srs.md#req-rel-001-backup-and-service-recovery), [REQ-FUNC-021](srs.md#req-func-021-commit-release-atomically), [REQ-SEC-002](srs.md#req-sec-002-server-enforced-authorization).

#### F2.2: Deadlock or lock timeout

**Failure:** Conflicting commands or a long transaction causes PostgreSQL to abort a transaction or exceed a lock wait deadline.

**Response:** Roll back the failed transaction. Retry only the whole safe operation with current eligibility checks and existing idempotency rules. Never continue using an aborted transaction.

**Residual effect:** A small group of users sees delayed or failed commands. Ordered locks prevent many cooperating deadlocks but cannot eliminate every database abort.

**Detection:** Database deadlock/lock-wait diagnostics and correlated API transaction failures show the contention without exposing capsule text.

**Resolution:** Release or terminate the blocking test/failed transaction, then re-read state and retry safely. Investigate recurring long transactions and lock-order violations.

**Ratings:** Effects: Minor impairment (1); Portion Affected: Less than 2% (1); Detection: Less than 5 min (0.5); Resolution: Less than 5 min (0.5); Likelihood: More than once a month (3). **IMPACT 1; RISK 3; category 1.**

**Assumptions:** Assume a localized conflict affects fewer than 2% of users and only mildly impairs the interaction after safe retry. Detection and recovery are each assumed below five minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Hold a conflicting lock and induce a transaction abort. Verify full rollback, preserved newer state and a safe retry with no duplicated activation or release.

**Traceability:** [REQ-FUNC-012](srs.md#req-func-012-edit-before-release), [REQ-FUNC-021](srs.md#req-func-021-commit-release-atomically), [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work).

#### F2.3: Database storage full

**Failure:** PostgreSQL storage or WAL capacity is exhausted and durable writes fail.

**Response:** Reject failed writes and roll back their transaction. Never acknowledge an activation, deletion or check-in before its commit. Preserve access restrictions when state is uncertain.

**Residual effect:** Core writes are unavailable for many users. Reads may also become unavailable; worker progress and backup completion can degrade on the same host.

**Detection:** Disk/WAL capacity alerts, database write errors, failed synthetic commands and stale worker progress identify the fault.

**Resolution:** Expand storage or remove only verified disposable files. Restore PostgreSQL health and validate integrity, pending work and backups before resuming normal operation.

**Ratings:** Effects: Major impairment of core functionality or data loss (7); Portion Affected: More than 50% (3); Detection: Less than 5 min (0.5); Resolution: More than 45 min (1.5); Likelihood: Less than once a year (1). **IMPACT 42; RISK 42; category 2.**

**Assumptions:** Assume shared storage exhaustion affects over half of users and severely impairs core commands. Detection is assumed below five minutes; safe repair may take more than 45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Exhaust storage on a disposable database volume. Assert failed commands do not partially commit or claim success; after capacity recovery, reconcile uncertain outcomes and pending work.

**Traceability:** [REQ-REL-001](srs.md#req-rel-001-backup-and-service-recovery), [REQ-FUNC-019](srs.md#req-func-019-perform-account-wide-check-in), [REQ-FUNC-021](srs.md#req-func-021-commit-release-atomically), [REQ-OBS-001](srs.md#req-obs-001-privacy-preserving-observability).

### I3: API / workers -> Redis

#### F3.1: Publish unavailable after commit

**Failure:** Redis is unavailable when an API or worker publishes a wake-up after committing domain state and pending work.

**Response:** Keep the committed state and pending rows. Do not roll back or report a committed domain action as uncommitted because dispatch failed. Recovery scans republish work after broker recovery.

**Residual effect:** Background notices and eligible releases are delayed. Released content can remain readable while PostgreSQL and API are healthy. Redis-backed auth rate limits separately fail closed as documented.

**Detection:** Publish failures, broker health and increasing age of pending work reveal the lost wake-up. Monitor authentication 503s separately.

**Resolution:** Restore Redis, run recovery scans and process due work without recreating cancelled jobs. Once all services are healthy, overdue eligible releases must meet the 60-second recovery target.

**Ratings:** Effects: Some reduction of functionality (3); Portion Affected: Between 2% and 50% (2); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 9; RISK 18; category 1.**

**Assumptions:** Assume delayed workflows and auth-dependent operations affect 2-50% of users. Residual functionality is reduced; detection is below five minutes and repair is assumed within 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Fail publication after a successful activation/release commit. Verify the domain result remains committed, pending rows survive, recovery discovers them and one logical release/notice results.

**Traceability:** [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-PERF-002](srs.md#req-perf-002-release-latency), [REQ-FUNC-024](srs.md#req-func-024-create-email-and-in-app-notices).

#### F3.2: Publish acknowledgment lost

**Failure:** Redis accepts a task but the producer times out before receiving confirmation and may publish the same task again.

**Response:** Treat acceptance as uncertain. Permit repeated wake-ups carrying the same domain identifiers; workers re-read state and apply idempotent handlers.

**Residual effect:** Duplicate tasks consume capacity but do not produce extra logical releases or notices. A small delay can remain while redundant work is discarded.

**Detection:** Producer timeouts combined with duplicate task/domain identifiers and no-op worker outcomes indicate ambiguous publication.

**Resolution:** Restore the connection and let workers reconcile committed state. Check uniqueness constraints and discard redundant work through normal idempotent processing.

**Ratings:** Effects: Minor impairment (1); Portion Affected: Less than 2% (1); Detection: Less than 5 min (0.5); Resolution: Less than 5 min (0.5); Likelihood: Multiple times a year (2). **IMPACT 1; RISK 2; category 1.**

**Assumptions:** Assume fewer than 2% of users see minor delay after duplicate suppression. Detection and recovery are each assumed below five minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Accept publication then drop its acknowledgment and republish. Run both tasks concurrently and assert one release event and one logical notice per event-recipient-channel.

**Traceability:** [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-FUNC-021](srs.md#req-func-021-commit-release-atomically), [REQ-FUNC-024](srs.md#req-func-024-create-email-and-in-app-notices).

#### F3.3: Broker credentials or ACL rejected

**Failure:** A deployment or credential rotation gives API/worker producers invalid Redis credentials or insufficient publication permissions.

**Response:** Fail publication visibly while retaining durable work. Never disable broker authentication as a workaround. Preserve database-backed domain outcomes.

**Residual effect:** Tasks from affected producers are delayed. If credentials are shared, scheduler/consumer and authentication-limit functions may also be affected.

**Detection:** Redis authentication/permission errors identify the cause; deployment checks and oldest pending work age reveal user impact.

**Resolution:** Restore valid secrets and least-required permissions, restart affected connections and run recovery scans. Verify publication and consumption using identifiers only.

**Ratings:** Effects: Some reduction of functionality (3); Portion Affected: Between 2% and 50% (2); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Less than once a year (1). **IMPACT 9; RISK 9; category 1.**

**Assumptions:** Assume an affected deployment cohort represents 2-50% of users and loses some functionality. Detection is below five minutes; configuration repair is assumed within 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Deploy wrong test credentials or deny publish permissions. Assert visible errors, no secret leakage, retained pending work and successful processing after correction.

**Traceability:** [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-SEC-004](srs.md#req-sec-004-stored-data-protection), [REQ-OBS-001](srs.md#req-obs-001-privacy-preserving-observability).

### I4: Celery Beat -> Redis

#### F4.1: Scheduler stopped

**Failure:** Celery Beat crashes, is paused or is omitted from a deployment, so periodic scan requests stop.

**Response:** Keep pending state in PostgreSQL and expose stale scheduler progress. Do not infer that absent tasks mean capsules are ineligible.

**Residual effect:** Scheduled releases, warning creation and recovery scans are delayed. Interactive access may remain available; missing warnings must still receive seven full days of grace after creation.

**Detection:** Last successful evaluation/recovery progress exceeds 60 seconds; the next one-minute monitoring sample alerts. Process health helps locate the stopped Beat.

**Resolution:** Restart one Beat, restore broker/worker health and scan due work. Process overdue eligible capsules within 60 seconds after full recovery and start delayed-warning grace at its actual commit time.

**Ratings:** Effects: Some reduction of functionality (3); Portion Affected: Between 2% and 50% (2); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 9; RISK 18; category 1.**

**Assumptions:** Assume 2-50% of users depend on a pending scheduled action during the incident. Reduced functionality is detected below five minutes; restart is assumed within 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Stop Beat across a due date and an inactivity expiry. Assert stale-progress alerts, no early release and, after restart, overdue processing plus seven full days for newly recorded warnings.

**Traceability:** [REQ-PERF-002](srs.md#req-perf-002-release-latency), [REQ-FUNC-018](srs.md#req-func-018-warn-and-grant-inactivity-grace), [REQ-OBS-001](srs.md#req-obs-001-privacy-preserving-observability).

#### F4.2: Overlapping schedulers

**Failure:** A redeploy, process pause or lease failure permits two Beat instances to publish overlapping scans.

**Response:** Use token-checked lease renewal where configured, but rely on idempotent workers, row locks and uniqueness constraints for correctness.

**Residual effect:** Repeated scans use extra capacity and may mildly delay a small number of requests. They must not double-release capsules or create duplicate logical notices.

**Detection:** Duplicate Beat instances/scan identifiers and repeated no-op evaluations identify overlap. Track processing latency as well as lease state.

**Resolution:** Stop the unintended scheduler, confirm one deployment owner and let duplicate tasks drain safely. Do not delete pending domain rows to clear the queue.

**Ratings:** Effects: Minor impairment (1); Portion Affected: Less than 2% (1); Detection: Less than 5 min (0.5); Resolution: Less than 5 min (0.5); Likelihood: Multiple times a year (2). **IMPACT 1; RISK 2; category 1.**

**Assumptions:** Assume a short overlap causes minor impairment to fewer than 2% of users. Detection and correction are each assumed below five minutes; occasional redeploy overlap is modeled as multiple times a year. Likelihood is an unmeasured frequency assumption.

**Planned test:** Run two Beat instances, including a lease-expiry overlap. Execute duplicate scans concurrently and assert a single release and logical notification while progress remains observable.

**Traceability:** [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-FUNC-021](srs.md#req-func-021-commit-release-atomically), [REQ-AVAIL-001](srs.md#req-avail-001-end-to-end-availability).

#### F4.3: Periodic scan publication fails

**Failure:** Beat remains alive but loses its Redis connection or permission when publishing evaluation/recovery tasks.

**Response:** Record failed publication and alert on stale completed work. A running Beat process alone must not count as healthy background processing.

**Residual effect:** Due evaluations and recovery are delayed until publication resumes. Already released content remains readable if API/database are healthy.

**Detection:** Beat publish errors and last completed scan age expose the fault, including when the Beat process health check still passes.

**Resolution:** Repair the scheduler-to-broker path and publish a fresh recovery scan. Rebuild due work from PostgreSQL instead of assuming missed queue messages survived.

**Ratings:** Effects: Some reduction of functionality (3); Portion Affected: Between 2% and 50% (2); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 9; RISK 18; category 1.**

**Assumptions:** Assume 2-50% of users are waiting on scheduled work. Detection is below five minutes; connectivity repair is assumed within 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Block only Beat-to-Redis traffic while keeping Beat alive. Verify stale-progress detection and database-backed catch-up without duplicate release after reconnecting.

**Traceability:** [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-PERF-002](srs.md#req-perf-002-release-latency), [REQ-OBS-001](srs.md#req-obs-001-privacy-preserving-observability).

### I5: Redis -> workers

#### F5.1: No available worker capacity

**Failure:** Workers stop consuming or a sustained backlog exhausts available processing capacity.

**Response:** Keep work durable and report stalled progress/backlog. Do not mark a capsule released or an email accepted merely because a task is queued.

**Residual effect:** Release, email and cleanup work is delayed. Prolonged delay can threaten release and retention deadlines even while the website is reachable.

**Detection:** Consumer count, oldest due-work age and completed evaluation/recovery timestamps reveal stalled or insufficient capacity.

**Resolution:** Restart workers or restore sufficient worker capacity on the existing topology. Drain applicable work without exceeding notification retry budgets; verify release and cleanup deadlines.

**Ratings:** Effects: Some reduction of functionality (3); Portion Affected: Between 2% and 50% (2); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 9; RISK 18; category 1.**

**Assumptions:** Assume delayed background workflows affect 2-50% of users. Detection is below five minutes; restoring adequate capacity is assumed within 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Stop consumers, then separately create a controlled backlog. Verify alerts and pending state; after recovery verify overdue release, bounded email attempts and suppression of deleted work.

**Traceability:** [REQ-PERF-002](srs.md#req-perf-002-release-latency), [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-COMP-001](srs.md#req-comp-001-bounded-retention-and-deletion-safety), [REQ-OBS-001](srs.md#req-obs-001-privacy-preserving-observability).

#### F5.2: Worker dies before acknowledgment

**Failure:** A worker process is terminated after receiving a task and before completing or acknowledging it.

**Response:** Allow redelivery where supported and let PostgreSQL recovery scans rediscover unfinished work. Do not rely on acks_late alone to cover every worker-loss mode.

**Residual effect:** A small number of tasks are delayed or repeated. Logical release/notification uniqueness must hold whether the interrupted task committed or rolled back.

**Detection:** Worker-loss events, outstanding task identifiers and incomplete database work indicate interruption. Progress age catches loss without redelivery.

**Resolution:** Start a healthy consumer and run recovery scanning. Re-read domain state before processing; recover expired notification claims without exceeding reserved attempt budgets.

**Ratings:** Effects: Minor impairment (1); Portion Affected: Less than 2% (1); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 1.5; RISK 3; category 1.**

**Assumptions:** Assume an isolated worker loss affects fewer than 2% of users with minor delay. Detection is below five minutes; restart and catch-up are assumed within 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Terminate a worker before acknowledgment with redelivery enabled and then with delivery deliberately lost. Verify both paths converge through redelivery or recovery scans with no duplicate domain result.

**Traceability:** [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-FUNC-021](srs.md#req-func-021-commit-release-atomically), [REQ-FUNC-025](srs.md#req-func-025-retry-and-expose-email-failures).

#### F5.3: Redis queue lost on restart

**Failure:** Redis restarts or loses queued messages before workers consume them.

**Response:** Recreate work from authoritative ACTIVE capsules, pending notifications and unfinished deletions in PostgreSQL. Redis must never contain the only release schedule.

**Residual effect:** Background work is delayed. Domain records survive broker loss, but the 60-second healthy release bound can be exceeded during the outage.

**Detection:** Broker restart plus stalled completed scans and rising age of due database work reveal missing tasks, even when the rebuilt queue is empty.

**Resolution:** Recover Redis and consumers, then run a database recovery scan. Revalidate current state, full inactivity grace and cancellation before dispatching work.

**Ratings:** Effects: Some reduction of functionality (3); Portion Affected: Between 2% and 50% (2); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 9; RISK 18; category 1.**

**Assumptions:** Assume 2-50% of users rely on lost queued work. Detection is below five minutes; broker restart and catch-up are assumed within 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Queue due work, erase only a disposable Redis dataset and restart. Verify reconstruction from PostgreSQL, no resurrection of cancelled jobs and overdue eligible release within 60 seconds after all services recover.

**Traceability:** [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-PERF-002](srs.md#req-perf-002-release-latency), [REQ-FUNC-018](srs.md#req-func-018-warn-and-grant-inactivity-grace).

### I6: Workers <-> PostgreSQL

#### F6.1: Eligibility changes during evaluation

**Failure:** Check-in, edit, pause, deletion or suspension commits after a worker's initial candidate read and invalidates its eligibility snapshot.

**Response:** Lock relevant accounts in UUID order, then capsule/dependent rows. Re-read membership, activation and current predicates under locks before committing. If check-in wins, another ANY predicate may still permit release.

**Residual effect:** Conflicting work may wait or be discarded. With the planned guards, stale reads do not cause early release or resurrect deleted access; a guard defect would be a severe confidentiality failure outside the residual score.

**Detection:** Correlate transaction-order audit metadata with rejected/no-op evaluations. Invariant checks must detect release contrary to the serialized state without storing message text.

**Resolution:** Re-evaluate from committed state. If an invariant violation is detected, block affected access and investigate; already disclosed content cannot be recalled.

**Ratings:** Effects: Minor impairment (1); Portion Affected: Less than 2% (1); Detection: Less than 5 min (0.5); Resolution: Less than 5 min (0.5); Likelihood: More than once a month (3). **IMPACT 1; RISK 3; category 1.**

**Assumptions:** Assume localized contention affects fewer than 2% of users with minor waiting after the guards work. Detection and convergence are each assumed below five minutes; this score does not claim the guards have been tested. Likelihood is an unmeasured frequency assumption.

**Planned test:** Race evaluation with check-in, pause, edit, deletion and suspension in both commit orders. Assert SRS race outcomes, current-activation checks and no unintended release, including DATE OR INACTIVITY behavior.

**Traceability:** [REQ-FUNC-019](srs.md#req-func-019-perform-account-wide-check-in), [REQ-FUNC-020](srs.md#req-func-020-combine-selected-conditions), [REQ-FUNC-021](srs.md#req-func-021-commit-release-atomically), [REQ-FUNC-027](srs.md#req-func-027-suspend-and-restore-accounts).

#### F6.2: Release transaction interrupted

**Failure:** A worker or database connection fails between updating capsule state and inserting the release event/logical notices, before commit.

**Response:** Roll back the complete transaction. Keep capsule state, unique release event and notifications atomic. Perform SMTP I/O only outside the committed domain transaction.

**Residual effect:** The affected capsule remains unreleased until safe reevaluation. There must be no readable half-release or notice for an uncommitted event.

**Detection:** Transaction-abort diagnostics, worker loss and pending eligible capsule age identify the incomplete operation.

**Resolution:** Restore worker/database health and rerun evaluation from committed state. Confirm no partial release/notification rows remain before accepting the recovered outcome.

**Ratings:** Effects: Some reduction of functionality (3); Portion Affected: Less than 2% (1); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 4.5; RISK 9; category 1.**

**Assumptions:** Assume an isolated interrupted transaction affects fewer than 2% of users, reducing functionality for those users. Detection is below five minutes; safe recovery is assumed within 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Inject failure between each release write and before commit. Assert all-or-nothing state, no premature content access or SMTP send and one logical release after recovery.

**Traceability:** [REQ-FUNC-021](srs.md#req-func-021-commit-release-atomically), [REQ-FUNC-024](srs.md#req-func-024-create-email-and-in-app-notices), [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work).

#### F6.3: Release committed before worker crash

**Failure:** The release transaction commits successfully, then the worker dies before completing the task or dispatching the notification relay.

**Response:** Preserve the committed release and outbox rows. Repeated evaluation re-reads RELEASED and does no new release; recovery scans dispatch pending notification work.

**Residual effect:** Content remains released and readable for eligible recipients. A few users may see delayed email or repeated harmless background work.

**Detection:** Committed release/outbox records combined with worker loss and pending notification age distinguish completed domain work from unfinished relay.

**Resolution:** Recover workers and relay the existing pending notice. Respect logical uniqueness and claim/attempt budgets rather than inserting a new release or notice.

**Ratings:** Effects: Minor impairment (1); Portion Affected: Less than 2% (1); Detection: Less than 5 min (0.5); Resolution: Less than 5 min (0.5); Likelihood: Multiple times a year (2). **IMPACT 1; RISK 2; category 1.**

**Assumptions:** Assume fewer than 2% of users see minor notification delay. Detection and recovery are each assumed below five minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Kill the worker immediately after commit and before relay/acknowledgment. Replay evaluation and run recovery scans; assert one release event, one logical notice and preserved original release timestamp.

**Traceability:** [REQ-FUNC-021](srs.md#req-func-021-commit-release-atomically), [REQ-FUNC-024](srs.md#req-func-024-create-email-and-in-app-notices), [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work).

### I7: Workers -> SMTP

#### F7.1: Temporary SMTP failure

**Failure:** SMTP is unreachable or returns a temporary 4xx response during a notification attempt.

**Response:** Record the failed reserved attempt and schedule the next fixed slot. Allow at most five attempts: initially, then approximately 5 minutes, 30 minutes, 2 hours and 24 hours from the first attempt.

**Residual effect:** Notices are delayed or ultimately fail. Eligible released content remains readable; verification, invitations and approval coordination may still be impaired for email-dependent users.

**Detection:** SMTP attempt errors, oldest pending notice age and failed-email counts expose delivery trouble separately from release processing health.

**Resolution:** Restore SMTP connectivity and use the remaining scheduled slots without bursting missed attempts. Expose exhausted cycles for an audited, deduplicated administrator retry.

**Ratings:** Effects: Some reduction of functionality (3); Portion Affected: Between 2% and 50% (2); Detection: Less than 5 min (0.5); Resolution: More than 45 min (1.5); Likelihood: More than once a month (3). **IMPACT 12; RISK 36; category 2.**

**Assumptions:** Assume email-dependent workflows affect 2-50% of users. Reduced functionality is detected below five minutes; transport recovery or the next successful slot may take more than 45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Return SMTP 4xx responses and later recover. Verify five-attempt maximum, fixed-slot behavior, obsolete-work suppression and continued authorized reading of released content.

**Traceability:** [REQ-FUNC-024](srs.md#req-func-024-create-email-and-in-app-notices), [REQ-FUNC-025](srs.md#req-func-025-retry-and-expose-email-failures), [REQ-AVAIL-001](srs.md#req-avail-001-end-to-end-availability).

#### F7.2: Permanent SMTP rejection

**Failure:** SMTP returns a permanent 5xx recipient/policy rejection that cannot be resolved by immediate automatic retries.

**Response:** Mark the notification FAILED when appropriate, stop that automatic cycle and show the failure to authorized operators. Never undo release or include capsule text in diagnostic logs.

**Residual effect:** A small group does not receive email. Existing accounts can still use in-app status; an unregistered or unverified invitee may be unable to complete the email-dependent workflow.

**Detection:** Permanent SMTP result and failed-notification status identify the failed recipient without exposing raw email bodies or secrets.

**Resolution:** Resolve the transport or participant configuration through supported operations. An administrator may start a fresh audited bounded retry cycle; changing an account email is outside this MVP.

**Ratings:** Effects: Some reduction of functionality (3); Portion Affected: Less than 2% (1); Detection: Less than 5 min (0.5); Resolution: More than 45 min (1.5); Likelihood: Multiple times a year (2). **IMPACT 6; RISK 12; category 1.**

**Assumptions:** Assume fewer than 2% of users are affected by an individual recipient rejection. Functionality is reduced, detection is below five minutes and resolution may exceed 45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Reject one recipient permanently. Assert visible failure, no retry storm, unchanged release/access state and one audited retry cycle after an authorized administrator action.

**Traceability:** [REQ-FUNC-024](srs.md#req-func-024-create-email-and-in-app-notices), [REQ-FUNC-025](srs.md#req-func-025-retry-and-expose-email-failures), [REQ-FUNC-030](srs.md#req-func-030-explain-current-status-and-history).

#### F7.3: SMTP outcome ambiguous

**Failure:** SMTP may accept a notice, but the connection times out before acceptance can be recorded in PostgreSQL.

**Response:** Consume the reserved attempt, retain uncertainty and apply bounded retry/expired-claim recovery. Do not claim inbox delivery or promise exactly-once email.

**Residual effect:** A recipient may receive a duplicate generic email. The logical notice and capsule release remain unique; an already-started send cannot be recalled after deletion.

**Detection:** SMTP timeout or expired claim plus attempt metadata shows an unknown transport outcome. Database status alone cannot prove whether the recipient got mail.

**Resolution:** Recover the claim using its token and expiry rules, then use only remaining attempt slots. Recheck applicability immediately before another send.

**Ratings:** Effects: Minor impairment (1); Portion Affected: Less than 2% (1); Detection: Less than 5 min (0.5); Resolution: Between 5 min and 45 min (1); Likelihood: Multiple times a year (2). **IMPACT 1.5; RISK 3; category 1.**

**Assumptions:** Assume fewer than 2% of users see a duplicate notice with minor impairment. Detection is below five minutes; claim recovery/next retry is assumed within 5-45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Accept an email then drop the SMTP response or kill the relay before recording acceptance. Verify possible duplicate transport, one logical notice, bounded attempts and no duplicate release.

**Traceability:** [REQ-FUNC-025](srs.md#req-func-025-retry-and-expose-email-failures), [REQ-REL-002](srs.md#req-rel-002-durable-repeatable-background-work), [REQ-FUNC-014](srs.md#req-func-014-delete-an-owned-capsule).

### I8: PostgreSQL <-> off-host backup

#### F8.1: Usable backup overdue

**Failure:** A backup job, upload or retention failure leaves no usable off-host recovery point within 24 hours.

**Response:** Alert on recovery-point age and repair the backup path. Keep the currently healthy service available, but report RPO exposure. Do not treat a local-only copy as an off-host backup.

**Residual effect:** Current users may see no immediate interruption, but a later destructive host loss can cause major data loss beyond the accepted RPO for over half of users.

**Detection:** Track successful usable off-host recovery-point age and job/upload failures. Age over 24 hours must produce an operator alert by the next one-minute monitoring sample.

**Resolution:** Repair backup credentials, storage or capacity and create and verify a fresh encrypted off-host snapshot. A later successful backup does not erase an earlier RPO breach.

**Ratings:** Effects: Major impairment of core functionality or data loss (7); Portion Affected: More than 50% (3); Detection: Less than 5 min (0.5); Resolution: More than 45 min (1.5); Likelihood: Multiple times a year (2). **IMPACT 42; RISK 84; category 3.**

**Assumptions:** Score the conditional host-loss consequence as major impairment/data loss for over half of users, rather than zero for a latent protection gap. Detection is within five minutes after the age threshold; repair may exceed 45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Fail the backup upload until age exceeds 24 hours. Verify the alert, missing-sample handling and a newly usable off-host recovery point after repair; measure its actual age.

**Traceability:** [REQ-REL-001](srs.md#req-rel-001-backup-and-service-recovery), [REQ-OBS-001](srs.md#req-obs-001-privacy-preserving-observability).

#### F8.2: Backup unusable or key unavailable

**Failure:** A selected snapshot is corrupt, incomplete or cannot be decrypted because the required key is unavailable during restoration.

**Response:** Do not reopen service using unverified state. Try another verified retained snapshot and available key; measure its recovery-point age and reconcile protected recovery records.

**Residual effect:** Host-loss recovery may exceed 24 hours or lose more than 24 hours of data. If no usable snapshot/key exists, permanent content loss is possible for most users.

**Detection:** Restore drills, integrity checks and decryption failures reveal unusable recovery points. A successful upload alone does not establish restorability.

**Resolution:** Recover the correct protected key or select a verified alternative backup. Restore and reconcile while public access/evaluation remain disabled; declare actual RPO/RTO breaches if targets cannot be met.

**Ratings:** Effects: Major impairment of core functionality or data loss (7); Portion Affected: More than 50% (3); Detection: Between 5 min and 15 min (1); Resolution: More than 45 min (1.5); Likelihood: Less than once a year (1). **IMPACT 52.5; RISK 52.5; category 2.**

**Assumptions:** Assume a restoration failure affects over half of users with major impairment or data loss. A restore drill is assumed to detect the fault in 5-15 minutes after starting; resolution exceeds 45 minutes. Dormant time before the drill is not included in that band. Likelihood is an unmeasured frequency assumption.

**Planned test:** Corrupt a disposable snapshot and separately withhold its test key. Verify both are rejected, attempt a verified alternative, time the full restore and measure the selected recovery-point age.

**Traceability:** [REQ-REL-001](srs.md#req-rel-001-backup-and-service-recovery), [REQ-SEC-004](srs.md#req-sec-004-stored-data-protection).

#### F8.3: Restored snapshot conflicts with recovery evidence

**Failure:** An older snapshot predates deletion, access removal or a committed release; protected evidence may be incomplete or its coverage watermark unknown.

**Response:** Keep public access and evaluation disabled during reconciliation. Apply deletion/access-removal and release records idempotently. If coverage cannot be established, deny affected records rather than invent state.

**Residual effect:** Affected content stays unavailable until reconciliation is safe. Planned gating prevents resurrection and repeated release, but unresolved coverage can extend the outage; previously disclosed content cannot be recalled.

**Detection:** Restore preflight compares snapshots with protected recovery records and the independent coverage watermark. Missing markers or inconsistent release/grant state block reopening.

**Resolution:** Obtain independent recovery evidence, reconcile removed grants/deletions and preserve known release identity/timestamp. Keep uncertain records blocked; do not reconstruct missing text or replay releases as new work.

**Ratings:** Effects: Major impairment of core functionality or data loss (7); Portion Affected: More than 50% (3); Detection: Between 5 min and 15 min (1); Resolution: More than 45 min (1.5); Likelihood: Less than once a year (1). **IMPACT 52.5; RISK 52.5; category 2.**

**Assumptions:** Assume a restore conflict can block core access for over half of users, giving major impairment even with fail-closed protection. Detection is assumed within 5-15 minutes of restore preflight; safe reconciliation may exceed 45 minutes. Likelihood is an unmeasured frequency assumption.

**Planned test:** Restore a snapshot from before deletion, grant removal and release. Repeat reconciliation and assert no restored access, no repeated logical release and denial when evidence publication or coverage is incomplete.

**Traceability:** [REQ-REL-001](srs.md#req-rel-001-backup-and-service-recovery), [REQ-FUNC-014](srs.md#req-func-014-delete-an-owned-capsule), [REQ-FUNC-023](srs.md#req-func-023-manage-invitation-dismissal-and-access-removal), [REQ-FUNC-028](srs.md#req-func-028-delete-an-account).

## 6. Validation and future fault-injection work

Artifact validation on 2026-12-03 confirmed eight matching interaction IDs, exactly three distinct failures per interaction, 24 complete workbook rows, six dropdown ranges and unchanged weighting values and styles. All 72 impact, risk and category results matched an independent calculation, including after recalculation of a disposable copy in LibreOffice. Input-change, missing-input and valid-zero checks passed in the authoring engine, and starting ratings were restored. All 100 local links/anchors checked across this document and the README resolved. The PNG, all narrative/rating rows and the three worksheets were visually reviewed. The inherited Cambria/Calibri theme was retained; authored worksheet cells use Calibri. These checks validate the model artifacts only.

Execute future fault injection in a disposable environment. Use the test attached to every failure ID and the SRS [outage/recovery](srs.md#sc-17-outages-and-recovery), [atomicity/races](srs.md#sc-11-atomicity-and-concurrent-actions), [notification](srs.md#sc-13-notifications-and-retries), [restore/retention](srs.md#sc-15-deletion-retention-and-restoration) and [observability](srs.md#sc-16-audit-and-observability) scenarios. Record detection time, time to safe recovery, pending-work age, affected cohort, release/notice uniqueness and content-access outcome. Trace IDs and opaque metadata must suffice without message text, passwords, tokens or raw email bodies.

A prevented fault needs positive evidence: no early/unauthorized release, no lost committed pending work, no resurrection of removed access, and no duplicated logical release/notice. Recheck both commit orders for state races. SMTP acceptance alone proves neither inbox delivery nor reading. Reassess the estimated ratings when measurements exist; application scenario statuses remain Planned until evidence is collected.
