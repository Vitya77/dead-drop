# Dead Drop: Architecture

This document details the architecture allocated in [SRS Chapter 4](srs.md#4-high-level-architecture). Diagrams are written as code in [Mermaid](https://mermaid.js.org/) and render directly on GitHub. The Graphviz sources in [diagrams/](diagrams/) remain the figures embedded into the SRS PDF.

## 1. Architectural style

Dead Drop is a **modular monolith with a single-page frontend and asynchronous workers**, deployed across Vercel, Supabase and one OCI Docker Compose backend host (see the [Deployment Model](deployment.md)):

* **SPA + BFF-less API.** Next.js serves the responsive UI; the browser calls the Django REST Framework API on the same HTTPS origin through a reverse proxy.
* **Modular backend.** One Django codebase is split into domain modules (identity, capsules, policy, participants, notifications, administration, audit). The API, Celery workers, and Celery Beat run the same image with different commands, so domain rules are shared rather than duplicated.
* **Database as the source of truth.** PostgreSQL holds all authoritative state, including pending work. Redis is only a broker: losing it delays work but never loses releases or notifications.
* **Event-driven background processing.** Release evaluation, email delivery, and cleanup run in workers with at-least-once semantics and idempotent handlers (see [concurrency.md](concurrency.md)).

Backend microservices and serverless task execution were rejected for the course MVP: one Django codebase and one authoritative PostgreSQL database keep multi-entity atomic transactions simple. Next.js is hosted on Vercel, PostgreSQL on Supabase, and long-running Django/Redis/Celery processes on one OCI Always Free VM. This distributed placement does not add redundant backend failover. Local development retains the complete single-host Compose topology.

## 2. Component view

```mermaid
flowchart TB
    browser["Browser<br/>in-memory access token / HttpOnly refresh cookie"]
    subgraph vercel["Vercel Hobby"]
        edge["HTTPS edge<br/>same-origin /api/v1 rewrite"]
        next["Next.js<br/>Responsive UI"]
        edge -->|UI| next
    end
    subgraph host["OCI VM: Docker Compose backend"]
        proxy["Caddy<br/>backend HTTPS ingress"]
        api["Django REST Framework<br/>identity, domain rules, authorization"]
        redis[("Redis<br/>identifier-only broker")]
        beat["Exactly one Celery Beat<br/>30-second scan requests"]
        worker["Celery workers<br/>evaluation, delivery, cleanup"]
        backup["Backup / recovery process<br/>reconcile before reopening"]
        proxy -->|private HTTP| api
        api -->|after-commit dispatch| redis
        beat -->|scan requests| redis
        redis -->|repeatable tasks| worker
    end
    db[("Supabase PostgreSQL<br/>authoritative state, outbox<br/>Data API disabled")]
    smtp["Brevo SMTP<br/>real credential mail / generic notices"]
    backups[("Private OCI Object Storage<br/>encrypted backups / protected recovery evidence")]
    browser -->|HTTPS| edge
    edge -->|HTTPS /api/v1| proxy
    api <-->|verified PostgreSQL TLS| db
    worker <-->|verified PostgreSQL TLS| db
    worker -->|STARTTLS| smtp
    db <-->|export / gated restore| backup
    backup <-->|HTTPS| backups
```

| Component | Responsibility | Key requirements |
| --- | --- | --- |
| Vercel edge / Caddy | Vercel serves the UI and rewrites `/api/v1` over HTTPS to Caddy; Caddy terminates backend TLS and routes to private Django. Enforce request limits at the appropriate boundary. | REQ-SEC-003 |
| Next.js | UI screens from SRS §7.1; keeps the access token only in memory; never decides release. | REQ-USE-001, REQ-PORT-001, REQ-SEC-001 |
| Django API | Registration, sessions, capsule commands, policy validation, object-level authorization, Problem Details errors. | REQ-FUNC-001…014, 019, 022, 023, 026…030, REQ-SEC-002 |
| PostgreSQL | Accounts, capsules, activations, grants, approvals, warnings, sessions, notification outbox, audit metadata. | REQ-REL-001, REQ-SEC-004, REQ-COMP-001 |
| Redis | Carries task identifiers only; no message text. | REQ-REL-002 |
| Celery Beat | Single scheduler emitting evaluation and recovery scans every 30 s. | REQ-PERF-002, REQ-REL-002 |
| Celery workers | Condition evaluation, atomic release, outbox relay to SMTP, deletion cleanup. | REQ-FUNC-015…018, 021, 024, 025 |
| Brevo / local Mailpit | Deployed SMTP delivers credential mail and generic notices; Mailpit captures local test mail only. Neither determines release. | REQ-FUNC-024, REQ-FUNC-025 |

## 3. Key flows

### 3.1 Login and refresh-token rotation

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant FE as Next.js (browser)
    participant API as Django API
    participant DB as PostgreSQL

    U->>FE: Submit email + password
    FE->>API: POST /api/v1/auth/login
    API->>DB: Verify credentials, account status
    API->>DB: INSERT session (family_id, expires_at = now + 7 d)
    API-->>FE: 200 {accessToken (15 min)} + Set-Cookie refresh (Secure, HttpOnly, SameSite=Strict)
    FE->>FE: Keep access token in memory only

    Note over FE,API: Access token expires or page reloads
    FE->>API: POST /api/v1/auth/refresh (cookie + X-CSRF-Token)
    API->>DB: SELECT session FOR UPDATE
    alt token current and session not revoked, within 7 days of login
        API->>DB: Rotate refresh token (mark previous as used)
        API-->>FE: 200 {accessToken} + new refresh cookie
    else previously used refresh token (replay)
        API->>DB: Revoke whole session family
        API-->>FE: 401 SESSION_REVOKED
    end
```

### 3.2 Capsule activation

```mermaid
sequenceDiagram
    autonumber
    actor O as Owner
    participant API as Django API
    participant DB as PostgreSQL
    participant R as Redis
    participant W as Worker

    O->>API: POST /api/v1/capsules/{id}/activate (If-Match, Idempotency-Key)
    API->>DB: BEGIN, lock account row, then capsule row
    API->>API: Validate content, policy, future date, recipients/approvers, active-slot limit
    alt validation fails
        API->>DB: ROLLBACK
        API-->>O: 422 / 409 Problem Details
    else valid
        API->>DB: INSERT activation (new id, server UTC timestamp)
        API->>DB: Clear approvals and warnings, set state = ACTIVE
        API->>DB: INSERT invitation + approval-request rows into outbox
        API->>DB: COMMIT
        API-->>O: 200 capsule (state ACTIVE, new ETag)
        API->>R: on_commit: enqueue relay_outbox
        R->>W: relay_outbox
        W->>DB: Read pending outbox rows, send, mark delivered
    end
```

### 3.3 Periodic evaluation and release

```mermaid
sequenceDiagram
    autonumber
    participant B as Celery Beat
    participant R as Redis
    participant W as Worker
    participant DB as PostgreSQL

    loop every 30 s
        B->>R: enqueue evaluate_due_capsules
    end
    R->>W: evaluate_due_capsules
    W->>DB: SELECT ids of ACTIVE capsules with possibly satisfied predicates
    loop each candidate id
        W->>DB: BEGIN, lock owner, then capsule
        W->>W: Recheck owner status, state, ALL/ANY policy with server UTC
        alt still eligible
            W->>DB: state = RELEASED, INSERT release_event (unique capsule_id)
            W->>DB: INSERT notifications + outbox rows
            W->>DB: COMMIT
        else not eligible / already released
            W->>DB: ROLLBACK (no side effects)
        end
    end
    W->>R: enqueue relay_outbox
```

## 4. Deployment summary

The [Deployment Model](deployment.md) owns the infrastructure inventory, ports, free-tier budgets, secrets, mixed automatic/manual release procedure and recovery runbook. Public demo containers are `proxy`, `api`, `worker`, `beat` and `redis`; Next.js and PostgreSQL are managed separately. The same backend image runs API/worker/Beat with different commands. Local development additionally runs `frontend`, `postgres` and `mailpit` on the Compose host. Secrets are supplied outside Git/images.

The [Monitoring & Alerting Model](monitoring-alerting-model.md) allocates operational metrics and alarms to OCI and independent once-per-minute authenticated API/background checks to Grafana Cloud Free (R9). A proposed scoped read-only ops interface supplies background progress; it is a design requirement, not an implemented endpoint or a change to the current OpenAPI. The component view above focuses on application/recovery traffic; the deployment diagram includes the external monitoring path.

The 99% monthly availability, 60-second release and 24-hour RPO/RTO are unverified SRS targets. Demo gap D-01 remains open pending implementation and verification of independent sampling, missing-data alerts, daily availability archives and a full calendar-month observation. Local checks and provider metrics cannot prove the monthly target. Free-provider pause, reclamation, quota and cross-provider network risks remain explicit.
