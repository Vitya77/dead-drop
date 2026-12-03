# Dead Drop: Security Model

**Baseline:** 2026-12-03. **Status:** design for the text-only course MVP; application controls and security tests are **Planned / Not verified**. This model covers **3 flows, 20 threats, and a detailed mitigation plan for the 10 highest-ranked threats**. A response is also defined for each remaining threat.

## 1. Scope and security objectives

The baseline is the [SRS](srs.md), [architecture](architecture.md), [data model and recovery policy](data-model.md), [concurrency design](concurrency.md), and [OpenAPI contract](api/openapi.yaml). The [resiliency model](resiliency.md) covers operational failures; this document considers how attackers can cause or exploit failures and misuse valid workflows. Its risk scores are separate from the RMA workbook and must not be combined with them.

The [Deployment Model](deployment.md) allocates Next.js/HTTPS routing to Vercel, PostgreSQL to Supabase, and Caddy/Django/Redis/Celery worker/one Beat to one OCI Docker Compose backend VM. Vercel rewrites browser `/api/v1` requests over HTTPS to Caddy and private Django. Brevo SMTP and private OCI recovery storage cross external boundaries. The browser retains one origin; there is no business BFF or client-side release authority. Local development alone runs the full stack with Mailpit on one host.

### 1.1 Objectives and limits

| Objective | Required invariant | Baseline |
| --- | --- | --- |
| Confidentiality | Before release, only the owner can read through the application. After release, only the owner and currently eligible recipients can read. Approver or administrator status alone never grants content access. | SRS §3.1; REQ-SEC-002 |
| Release integrity | Only an ACTIVE capsule with an active owner and a satisfied current ALL/ANY policy can release. Every required approver must be eligible; one approval is not a majority vote. | REQ-FUNC-015…021; concurrency shared rules |
| Identity and session integrity | Verified email, current account status, current session, and object authorization are all checked; a valid token signature alone is insufficient. | REQ-SEC-001, REQ-SEC-002, REQ-SEC-005 |
| Availability without bypass | An outage must not produce fail-open reads, synthetic check-ins, shortened grace, or an invented successful mutation. | REQ-FUNC-018, REQ-FUNC-019, REQ-REL-002 |
| Deletion and safe recovery | Committed deletion/removal immediately prevents subsequent authorized access. Restoring a snapshot must not resurrect rights or repeat a known release as a new event. | REQ-COMP-001, REQ-REL-001 |
| Accountability with minimization | Actions are explainable using metadata without collecting message text or authentication secrets in logs. | REQ-FUNC-029, REQ-OBS-001 |

This is server-managed security, **not end-to-end encryption**. The backend and privileged infrastructure operators can process plaintext. Disk/backup encryption protects copied storage under its key-access assumptions; it does not hide data from a running compromised server or root operator. The restricted administrator dashboard is a separate, narrower privilege boundary.

Files, native apps, offline operation, MFA, E2EE, multi-host failover, and legal inheritance verification remain outside the MVP. Email ownership is not proof of a person's legal identity or an owner's health. An intentionally authorized recipient can copy disclosed text; deletion cannot recall that copy or an email already sent.

### 1.2 Assets and adversaries

| Asset | Exposure or unauthorized change to prevent |
| --- | --- |
| Capsule text, title, participant identities and policy | Early disclosure, cross-account access, wrong audience, unintended release; metadata can also be personal data. |
| Password hashes, one-time tokens, access/refresh tokens and session state | Account takeover, token replay, forged identity and continued access after revocation. |
| Activations, approvals, check-ins, warnings and release events | Stale authorization, duplicate release, skipped conditions or shortened inactivity grace. |
| Grants, deletion markers, release evidence and reconciliation watermark | Restored access, revived deleted accounts, repeated release or falsely certified recovery coverage. |
| Database, broker, backups, signing/encryption keys and deployment credentials | Bulk compromise, forged work, data destruction and denial of service. |
| Audit events and operational signals | Undetected misuse, erased evidence, or secondary disclosure through diagnostics. |

Model the following adversaries: an unauthenticated Internet attacker; an authenticated malicious user; a recipient or approver misusing a valid role; an attacker controlling a user's mailbox, browser session or account; a malicious/compromised dashboard administrator; and a malicious/compromised infrastructure operator. A user may hold multiple independent roles. Human approvers can approve dishonestly, and colluding eligible approvers can satisfy an approval predicate; the application cannot establish whether their real-world judgment is truthful.

The initial model assumes a public Internet deployment, ordinary personal accounts, synthetic test data, and no measured incident history. The owner must review canonical recipient emails and the ALL/ANY summary before activation. Wrong but genuinely verified recipient addresses and compromised mailboxes remain risks even when authorization works as designed.

### 1.3 Trust boundaries

| ID | Boundary | Required enforcement |
| --- | --- | --- |
| TB1 | Untrusted browser/Internet → public HTTPS proxy | TLS, allowed origin/host, request limits; never trust browser roles, clocks or hidden UI controls. |
| TB2 | Vercel routing → public Caddy ingress → private Django tier | Verify cross-provider HTTPS, fixed frontend Origin, allowed hosts and sanitized proxy headers; do not cache private responses. Django authenticates and authorizes even through direct backend access. UI serving has no database/broker authority. |
| TB3 | OCI backend → Supabase PostgreSQL; backend → private Redis | Verified PostgreSQL TLS/session pooler, restricted roles and disabled Supabase Data API. Redis stays inside Docker. PostgreSQL owns state; queued payloads never prove release eligibility. |
| TB4 | Application host → SMTP/mailbox | Encrypted deployed SMTP; generic capsule notices and authenticated-view links. Verification/reset email credentials are a separate sensitive class. |
| TB5 | Application host → independent recovery storage | Encrypted snapshots, separately restricted keys/evidence access, bounded retention and verified reconciliation coverage. |
| TB6 | Human operator → dashboard or infrastructure | Dashboard authorization differs from root/database/backup access; restrict and audit each privilege separately. |

Only backend containers share the OCI VM compromise boundary. Vercel, Supabase and Brevo are separate provider trust domains with privileged operator access; the chosen Supabase Frankfurt project may share underlying cloud infrastructure with other managed providers, so provider failures are not necessarily independent; database and recovery traffic cross provider/service boundaries. Separate OCI buckets are off-host but still share OCI account/region exposure. The diagrams show logical access boundaries, not independent security domains capable of containing root. Arrows are numbered logical data exchanges, not new endpoints or an assertion that all operations already have API definitions. Datastores are cylinders; other internal nodes are processes; external nodes represent people or services.

## 2. Flow threat models

### F1 — Identity, sessions and account recovery

```mermaid
flowchart TB
    user["User browser / mailbox reader<br/>Untrusted client"]
    smtp["SMTP / user mailbox<br/>External credential delivery"]
    subgraph V1["Vercel managed UI / routing boundary"]
        proxy1["Vercel HTTPS edge<br/>TB1: public browser ingress"]
        ui1["Next.js<br/>UI serving only"]
    end
    subgraph H1["OCI backend VM compromise boundary"]
        ingress1["Caddy HTTPS ingress<br/>TB2: cross-provider transport"]
        subgraph S1["TB2: private application services"]
            api1["Django identity API<br/>Credential, origin and session checks"]
            worker1["Celery mail worker"]
        end
        subgraph D1["TB3: private broker access"]
            redis1[("Redis<br/>Task identifiers")]
        end
    end
    subgraph P1["Supabase managed database boundary"]
            db1[("Supabase PostgreSQL<br/>Accounts, token hashes, sessions, pending mail")]
    end
    user -->|"F1.1 HTTPS credentials, token exchange, refresh cookie and CSRF header"| proxy1
    proxy1 -->|"F1.2 UI assets"| ui1
    proxy1 -->|"F1.3 Auth requests and Origin"| ingress1
    ingress1 -->|"Private HTTP; preserve auth and Origin"| api1
    api1 <-->|"F1.4 Verify identity, consume token, rotate or revoke session"| db1
    api1 -->|"F1.5 After-commit mail task identifier"| redis1
    redis1 -->|"F1.6 Repeatable mail task"| worker1
    worker1 <-->|"F1.7 Claim pending mail and record result"| db1
    worker1 -->|"F1.8 TB4: verification/reset link via SMTP"| smtp
    smtp -->|"F1.9 Sensitive link to address owner"| user
    api1 -->|"F1.10 Via proxy: access token and refresh Set-Cookie, or safe error"| user
```

The browser keeps the 15-minute access token in memory. Refresh uses a Secure, HttpOnly, SameSite=Strict cookie and CSRF/origin checks; rotation never extends the seven-day absolute session. Password reset revokes existing sessions but does not check in, change policy, clear approvals or unsuspend an account. One-time verification/reset tokens are purpose-bound, expiring and atomically single-use; stored token hashes are not email delivery payloads.

The returned links convey verification/recovery credentials, **not capsule read grants**. Capsule invitations and release notices remain generic. Public registration/reset responses must not reveal whether an address exists. Logout, reset, suspension and deletion are checked on subsequent access-token requests, not just the next refresh.

**Attacker paths:** guess or steal credentials; leak a reset link; replay a token; exploit cross-site requests; use injected script to act as the browser; or exploit inconsistent email matching. Threats: T02–T05, T09, T11, T14, T16, T18–T20. Contract/design gaps G1 and G2 below must be resolved before this flow can pass application acceptance.

### F2 — Capsule authoring, activation, release and reading

```mermaid
flowchart TB
    actor2["Owner / recipient / approver / admin browser<br/>Independent roles; TB6 for admin actions"]
    smtp2["SMTP / mailbox<br/>Generic capsule notices only"]
    subgraph V2["Vercel managed UI / routing boundary"]
        proxy2["Vercel HTTPS edge<br/>TB1: public browser ingress"]
        ui2["Next.js<br/>Escaped text and policy preview"]
    end
    subgraph H2["OCI backend VM compromise boundary"]
        ingress2["Caddy HTTPS ingress<br/>TB2: cross-provider transport"]
        subgraph S2["TB2: private application services"]
            api2["Django API<br/>Identity, object permissions and domain commands"]
            beat2["One Celery Beat<br/>30-second scan requests"]
            worker2["Celery workers<br/>Recheck current eligibility under locks"]
        end
        subgraph D2["TB3: private broker access"]
            redis2[("Redis<br/>Identifiers, no message text")]
        end
    end
    subgraph P2["Supabase managed database boundary"]
        db2[("Supabase PostgreSQL<br/>Text, grants, activations, approvals, warnings, outbox")]
    end
    actor2 -->|"F2.1 HTTPS author, activate, approve, check-in or read request"| proxy2
    proxy2 -->|"F2.2 UI assets"| ui2
    proxy2 -->|"F2.3 Bearer-authenticated commands and queries"| ingress2
    ingress2 -->|"Private HTTP; preserve auth and Origin"| api2
    api2 <-->|"F2.4 Authorized reads and atomic domain transactions"| db2
    api2 -->|"F2.5 After-commit work identifier"| redis2
    beat2 -->|"F2.6 Scan request"| redis2
    redis2 -->|"F2.7 Repeatable evaluation or relay task"| worker2
    worker2 <-->|"F2.8 Recheck, commit release and outbox, or suppress obsolete work"| db2
    worker2 -->|"F2.9 TB4: generic notice and authenticated-view link"| smtp2
    api2 -->|"F2.10 Via proxy: role-filtered status or authorized content"| actor2
```

Activation validates content, participant limits, canonical emails, future date and the 20-active-capsule limit, then creates a new activation identity. Editing an ACTIVE capsule pauses it and invalidates its old approvals/warnings; release freezes text, policy and participant sets. The owner cannot approve their own capsule. A recipient who registers later may read only after verifying the matching email and passing current grant/state checks.

Evaluation locks affected accounts in UUID order, then capsules, then activation/dependent rows. An approval-based release includes all required approver accounts in the lock set; membership is revalidated after locking. Current ACTIVE state, owner eligibility and selected predicates are recomputed. Under ALL, every selected condition is required; under ANY, one satisfied condition suffices even if another approval or warning is pending. Lifecycle and account gates apply to both operators.

Inactivity uses the later of activation and the latest explicit owner check-in. Seven full elapsed days of grace start at the committed in-app warning, not its SMTP delivery. Client clocks, login, reset, queue order and email acceptance cannot satisfy conditions. Release and one logical event-recipient-channel notification commit atomically; repeated tasks cannot create another release. Content reads and idempotent response replay recheck current authorization.

**Attacker paths:** swap capsule/assignment IDs; submit server-owned fields; replay an old approval; race a check-in/deletion; forge a queued task; manipulate time; exhaust check-in capacity; or leak text through previews, errors and caches. Threats: T01, T04–T09, T11–T16, T18–T20.

### F3 — Access removal, deletion, backup and restore

```mermaid
flowchart TB
    user3["Owner / recipient browser<br/>Delete own data or remove own access"]
    operator3["TB6: privileged infrastructure operator"]
    subgraph H3["OCI backend VM compromise boundary"]
        ingress3["Caddy HTTPS ingress<br/>TB2: cross-provider transport"]
        subgraph S3["TB2: private application services"]
            api3["Django deletion / removal commands"]
            cleanup3["Worker cleanup<br/>Recheck tombstones and deadlines"]
            restore3["Backup / restore process<br/>Public access and evaluation gate"]
        end
    end
    subgraph D3["TB3: Supabase managed database boundary"]
        db3[("PostgreSQL<br/>Live state, tombstones and recovery obligations")]
    end
    subgraph O3["TB5: private OCI recovery storage / separate permissions"]
        backup3[("Encrypted snapshots<br/>30-day expiry from creation")]
        evidence3[("Protected removal and release evidence<br/>Coverage watermark outside restored snapshot")]
    end
    proxy3["Vercel HTTPS edge<br/>TB1: public ingress"]
    user3 -->|"F3.1 HTTPS authenticated deletion or removal"| proxy3
    proxy3 -->|"HTTPS API rewrite"| ingress3
    ingress3 -->|"F3.2 Authorized command"| api3
    api3 <-->|"F3.3 Lock, revoke access, suppress work, record obligation"| db3
    cleanup3 <-->|"F3.4 Purge primary personal data within 30 days"| db3
    db3 -->|"F3.5 Publish minimal removal and release evidence; reconcile coverage"| evidence3
    operator3 -->|"F3.6 Restricted backup / restore invocation"| restore3
    db3 <-->|"F3.7 Snapshot or restore while gated"| restore3
    restore3 <-->|"F3.8 Encrypted off-host snapshot transfer"| backup3
    evidence3 -->|"F3.9 Protected evidence and independently established coverage"| restore3
    restore3 -->|"F3.10 Apply removals and known releases before reopening"| db3
    api3 -->|"F3.11 Via proxy: committed outcome, no deleted content"| user3
```

F3.5 is a logical publication path implemented by the backend/recovery process, not a database-to-object-store atomic commit. A crash can occur between the database obligation and its protected external publication. Restore remains closed if independent coverage cannot be established; an asynchronous copy alone does not remove this gap. F3.10 is a prerequisite for reopening access/evaluation, not a public API.

Deletion revokes access immediately; cleanup can take up to 30 days. Backups expire at most 30 days after creation, so a snapshot made just before primary cleanup can retain text for up to 60 days after deletion. Audit expires after 90 days and cannot replace protected recovery evidence. Removal markers remain for at least 60 days and longer while a retained snapshot can resurrect rights; release evidence remains for the capsule lifetime and until relevant snapshots expire.

Recovery applies grant-generation-specific removals, account deletion and known releases idempotently. Old removal evidence must not remove a legitimately re-invited new grant, while re-registering a deleted email must not revive old roles. A missing or uncertain released record remains inaccessible rather than being reconstructed or re-released. The same gate applies to restored drill/staging copies.

**Attacker paths:** restore a pre-deletion snapshot; replace the recovery ledger or watermark; retain a decrypted drill copy; resurrect a deleted account through email matching; or purge evidence with ordinary audit cleanup. Threats: T01, T08–T10, T14–T19.

## 3. Threat identification and ranking

The method follows [OWASP's Threat Modeling Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Threat_Modeling_Cheat_Sheet.html): model the system, identify threats, decide responses, and validate. STRIDE supplies prompts; the following ordinal matrix is a **project-specific prioritization aid**, not an OWASP score, measured probability or certification. Business-logic abuse and malicious concurrency are included alongside technical attacks.

### 3.1 Rating rules

| Rating | Likelihood: feasibility/exposure before the proposed controls | Impact: worst credible consequence |
| --- | --- | --- |
| 1 | Requires privileged/internal access, an uncommon operational condition, or a difficult prerequisite. | Limited metadata/UX effect without content disclosure or changed release/access rights. |
| 2 | Feasible with a normal account, crafted sequence/race, or a plausible configuration/operational mistake. | Bounded disruption or account/session workflow abuse without established irreversible content disclosure. |
| 3 | Low-cost repeatable attack against public identity/object/input surfaces without a privileged foothold. | Unauthorized text disclosure, takeover enabling it, irreversible wrong release, resurrected access, bulk loss or sustained core-service denial. |

`Risk = likelihood × impact`: **Low 1–2; Medium 3–4; High 6–9**. Products of 5, 7 and 8 are not possible. Rank by initial score descending, then impact descending, then threat ID ascending for equal scores. ID tie-breaking is administrative, not evidence of a security difference. The top-ten plan therefore does not justify deferring other High threats.

Initial risk assumes the listed preventive controls are absent or ineffective while retaining the architecture and business purpose. Projected residual risk assumes all linked controls and tests succeed; it is not an observed reduction. Impact remains 3 where exploitation still discloses text. Ratings do not shrink merely because the application is a course project. Reassess with actual deployment exposure, testing and incidents.

### 3.2 Threat register

STRIDE: **S** Spoofing, **T** Tampering, **R** Repudiation, **I** Information Disclosure, **D** Denial of Service, **E** Elevation of Privilege. Each row states an attacker capability, action and consequence. All treatments are **Mitigate**, with the explicit residual limits in §4; none is marked implemented.

| ID | Flow / boundary / exchange | STRIDE | Attack scenario and consequence | Initial L × I = risk; rationale | Projected residual | Response / test |
| --- | --- | --- | --- | --- | --- | --- |
| T01 | F2/F3; TB2–3; F2.4, F2.10, F3.3 | I, E | A normal user substitutes capsule, notification or assignment IDs, or replays a cached success after access removal, to read another capsule or mutate its grants. | 3 × 3 = **9 High**; public object IDs are readily replayed and text disclosure is irreversible. | 1 × 3 = **3 Medium** | M01 / V01 |
| T02 | F1; TB1/4; F1.1, F1.8–9 | S, T, I | An attacker guesses, steals, reuses or substitutes a purpose/account-mismatched verification/reset token and takes over an account. | 3 × 3 = **9 High**; public recovery is repeatable; takeover exposes owned/released text. | 1 × 3 = **3 Medium** | M02 / V02 |
| T03 | F1; TB1; F1.1–4 | S, D | Automated credential stuffing and response/timing enumeration identify accounts and reuse passwords, or lock victims out through throttling abuse. | 3 × 3 = **9 High**; public credential entry is cheap to automate and takeover defeats participant identity. | 2 × 3 = **6 High** | M03 / V03 |
| T04 | F1/F2; TB1/3; F1.4, F1.10, F2.3 | S, E | A stolen token is replayed, a signed-but-revoked access token is accepted, or forged token claims bypass server state. | 3 × 3 = **9 High**; bearer replay is simple once obtained; stale sessions expose text and permit owner actions. | 1 × 3 = **3 Medium** | M04 / V04 |
| T05 | F1/F2; TB1–2; F2.2, F2.10 | S, T, I | A malicious participant stores script in text/title/display fields; rendering executes it in a victim's origin and steals content or performs authorized actions. | 3 × 3 = **9 High**; ordinary stored inputs reach browsers; HttpOnly does not prevent in-origin actions. | 1 × 3 = **3 Medium** | M05 / V05 |
| T06 | F2; TB2–3; F2.3–4 | T, E | A caller injects owner/state/release fields, malformed policy or query syntax; weak write validation changes audience, release state or database queries. | 2 × 3 = **6 High**; crafted writes require usable domain context; forged state or injection can release/expose text. | 1 × 3 = **3 Medium** | M06 / V06 |
| T07 | F2; TB2–3; F2.4, F2.8 | S, T, E | An invited approver replays an old activation/another assignment or submits duplicates to satisfy a changed capsule's approval condition. | 2 × 3 = **6 High**; requires an assignment and crafted sequence; wrong approval can cause irreversible release. | 1 × 3 = **3 Medium** | M07 / V07 |
| T08 | F2/F3; TB3; F2.4, F2.8, F3.3 | T, E | A user races release with check-in, edit, removal, deletion or suspension; a stale worker decision releases text despite the earlier committed restriction. | 2 × 3 = **6 High**; concurrent timing is feasible with account access; the outcome changes release/access irreversibly. | 1 × 3 = **3 Medium** | M08 / V08 |
| T09 | F1/F2/F3; TB2/4/5; F1.8, F2.9–10, F3.8 | I | An observer obtains text/tokens from errors, previews, shared caches, logs, outbox payloads or retained export/drill files rather than the authorized content endpoint. | 2 × 3 = **6 High**; requires a leaking surface or configuration; secondary copies bypass later revocation. | 1 × 3 = **3 Medium** | M09 / V09 |
| T10 | F3; TB3/5; F3.7–10 | T, I, E | An operator/attacker restores a snapshot predating deletion, opt-out or release and reopens it without reconciliation, reviving access or sending a release again. | 2 × 3 = **6 High**; a plausible restore mistake or misuse is enough; deleted text/rights can return. | 1 × 3 = **3 Medium** | M10 / V10 |
| T11 | F1/F2; TB1; F1.1, F2.1 | S, T, D | A hostile site submits login or cookie-authenticated refresh/logout requests, swaps the victim's session, or frames a confirmation to induce a valid action. | 2 × 2 = **4 Medium**; browser interaction is needed; pure CSRF cannot supply the in-memory bearer token, but session disruption and misleading actions remain. | 1 × 2 = **2 Low** | M11 / V11 |
| T12 | F2; TB3/6; F2.8 | T | An attacker with time-service/host influence advances server time, or exploits client-time trust, to satisfy DATE/inactivity before the intended instant. | 1 × 3 = **3 Medium**; authoritative clock manipulation needs a privileged foothold; early release is irreversible. | 1 × 3 = **3 Medium** | M12 / V12 |
| T13 | F2; TB3; F2.5–8 | S, T, E | A broker-access attacker injects/reorders task IDs or unsafe serialized payloads; workers trust queued eligibility or execute attacker-controlled data. | 1 × 3 = **3 Medium**; requires broker/producer access; unsafe consumption can expose the shared backend. | 1 × 3 = **3 Medium** | M13 / V13 |
| T14 | F1/F2/F3; TB1/3; F1.1, F2.1, F2.8, F3.4 | D, T | A user floods auth, drafts, mail or evaluation work, exhausting the shared host. Blocking check-in through inactivity and grace can contribute to unwanted release after recovery. | 2 × 3 = **6 High**; sustained saturation is plausible on the single backend VM or through managed-service quotas; core denial and conditional wrong release are severe. | 2 × 3 = **6 High** | M14 / V14 |
| T15 | F2/F3; TB6; F2.3, F3.6 | E, T, I | A malicious/compromised dashboard administrator reads content through broad serializers or overrides release; a root operator reads live plaintext or changes policy directly. | 1 × 3 = **3 Medium**; privileged access is required; dashboard escape or root misuse can disclose all text. | 1 × 3 = **3 Medium** | M15 / V15 |
| T16 | F1/F2/F3; TB3/5/6; F1.4, F2.8, F3.8 | S, T, I, D, E | Stolen deployment/backup credentials, an exposed internal port or a vulnerable runtime dependency gives an attacker database, keys or host access; snapshots are stolen/decrypted or data destroyed. | 1 × 3 = **3 Medium**; needs an internal/privileged foothold or exploitable deployment; blast radius includes the backend VM, remotely accessible database and retained backups. | 1 × 3 = **3 Medium** | M16 / V16 |
| T17 | F3; TB5/6; F3.5, F3.9 | T, R, E | A recovery-storage writer removes/rolls back a deletion marker, release record or coverage watermark; restore falsely appears safe. | 1 × 3 = **3 Medium**; protected-store write access is required; snapshot-independent evidence can no longer prevent resurrection. | 1 × 3 = **3 Medium** | M17 / V17 |
| T18 | F1/F2/F3; TB3/6; F1.4, F2.4, F2.8, F3.3 | R, T | A privileged actor edits/purges audit or injects false log lines to hide unauthorized session/security actions, administration, approvals or deletion. | 1 × 2 = **2 Low**; requires evidence access; investigation is impaired. Content/state tampering is additionally scored under T15–T17. | 1 × 2 = **2 Low** | M18 / V18 |
| T19 | F1/F2/F3; TB2–3; F1.4, F2.4, F3.10 | S, I, E | A user exploits inconsistent canonical emails or re-registers a deleted email to inherit an erased recipient/approver role. An owner mistypes a genuinely controlled address. | 2 × 3 = **6 High**; registration and address variations are accessible; wrong identity binding discloses text or supplies an approval. | 1 × 3 = **3 Medium** | M19 / V19 |
| T20 | F1/F2; TB1/3/4; F1.1, F1.4, F1.8, F2.1, F2.4, F2.9 | S, T, I | A network attacker intercepts credential/content traffic through HTTP, invalid cross-provider TLS validation (including Supabase), plaintext deployed SMTP, or poisons an application link's host. | 1 × 3 = **3 Medium**; needs network influence or transport misconfiguration; stolen credentials permit disclosure. | 1 × 3 = **3 Medium** | M20 / V20 |

Likelihood is coarse: T12/T13/T15–T18/T20 need stronger prerequisites than a public login attempt. This does not make a root or recovery-store compromise harmless. T06/T07 use likelihood 2 for the domain-specific write/assignment sequence; T01 uses 3 because merely replaying an exposed read identifier needs no lifecycle preparation. Low confidence or changed exposure requires rerating, not treating these estimates as frequencies.

### 3.3 STRIDE coverage review

All six prompts were reviewed for every flow. A cell names representative threats, not an additional independent risk to add to the register.

| Flow | S | T | R | I | D | E |
| --- | --- | --- | --- | --- | --- | --- |
| F1 | T02–T04 | T02, T11, T16 | T18: shared audit integrity, including session/security actions | T02, T04, T09, T20 | T03, T11, T14 | T04, T16, T19 |
| F2 | T04, T07, T13 | T06–T08, T12–T13 | T18 | T01, T05, T09 | T14 | T01, T06–T08, T15 |
| F3 | T19: revived identity/roles | T08, T10, T17 | T17–T18 | T09–T10, T16 | T14, T16 | T10, T15, T17, T19 |

## 4. Mitigation plan

**B** means an existing baseline obligation from the SRS/data/concurrency model. **A** means an additional implementation/deployment recommendation made by this model; it does not silently amend the SRS or OpenAPI. Both are planned, not proof of protection. Backend, frontend and operations are responsible roles, not claims that named people have been assigned.

### 4.1 Ten highest-ranked threats

T01–T05 score 9; T06–T10 are the first five score-6 threats under the published tie rule. T14 and T19 also score 6 and remain required work in §4.2. M01–M10 provide the minimum detailed plan requested; their checks are specified in §5.

#### M01 — Enforce object authorization (T01)

- **Prevent:** **B:** scope lists, details, mutations, notifications and content by current identity/relationship. Recipient reads require RELEASED, an eligible account and a retained grant; approver/admin status alone never suffices. Check authorization before replaying idempotency responses and invalidate sensitive snapshots on access loss. Use anti-enumeration 404 for unrelated resources as specified in the error contract.
- **Detect/respond:** **A:** count denied cross-object operations using opaque actor/object references; investigate repeated denials without logging request content. **B:** refuse access on missing/uncertain authoritative state.
- **Owner/stage:** backend during implementation; frontend must use role-filtered responses. **Acceptance:** V01. **Residual:** one missed query/serializer path can still disclose text; UUIDs and hidden buttons are not controls. Trace: REQ-SEC-002, REQ-FUNC-022/023; data model §3.1.

#### M02 — Protect verification and recovery (T02)

- **Prevent:** **B:** hash stored tokens; bind account and purpose; consume atomically once; verification TTL ≤24 hours and reset TTL ≤1 hour; replacement invalidates earlier same-purpose tokens. Reset revokes all existing sessions without changing account suspension, check-in or capsule policy. **A:** generate tokens from 32 cryptographically random bytes encoded URL-safely; construct links from the configured public origin, never an untrusted Host header. Keep credential-link pages free of third-party scripts/resources, use `Referrer-Policy: no-referrer`, and redact link/query/body secrets at proxy and application sinks. Resolve G1/G2 before implementation is considered complete.
- **Detect/respond:** **A:** aggregate invalid/consumed-token attempts and unusual reset volume without token values; throttle requests and investigate suspicious resets. Reject invalid input without a partial password/session update.
- **Owner/stage:** backend + frontend during implementation; operations verifies delivery/logging before deployment. **Acceptance:** V02. **Residual:** control of the invited mailbox can still confer account control; MFA remains deferred. Trace: REQ-FUNC-001/002/004, REQ-SEC-005; OneTimeToken model. Additional guidance: [OWASP password recovery](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html).

#### M03 — Resist credential abuse (T03)

- **Prevent:** **B:** supported adaptive salted password hashing, 12–128-character inputs, generic public registration/recovery and invalid-credential responses. Throttle five failed logins for an account/client pair within 15 minutes; apply IP-level controls so varying email cannot bypass limits. **A:** define client identity from a server-issued identifier and trusted proxy address handling, not an arbitrary client header; add bounded per-account and global abuse limits to address distributed attempts, while preserving normal login/check-in capacity. Avoid an attacker-triggerable permanent account lock. Calibrate hash cost and limits on the reference host before deployment.
- **Detect/respond:** **A:** track failed-login/throttle counts and distributed attempts using minimized identifiers; temporarily restrict abusive sources and review victims' sessions. Compare externally observable response shape and timing for enumeration.
- **Owner/stage:** backend during implementation; operations calibrates and verifies limits before deployment. **Acceptance:** V03. **Residual:** reused/phished valid passwords and distributed attacks remain High without MFA; a passing rate-limit test cannot make this Low. Trace: REQ-SEC-005; REQ-PERF-001. Additional guidance: [OWASP authentication and throttling](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html).

#### M04 — Validate and revoke sessions (T04)

- **Prevent:** **B:** 15-minute in-memory access tokens; Secure/HttpOnly/SameSite=Strict refresh cookie; absolute seven-day session; atomic refresh rotation and consumed-token retention through session expiry. Check current account status, session expiry/revocation on every protected operation. Reuse revokes the session family. **A:** use the selected library's explicit signing algorithm/key configuration and validate token type, expiry and session/account binding; reject malformed or wrongly signed tokens. Coordinate refresh requests across browser tabs to avoid accidental legitimate replay; do not weaken replay rejection.
- **Detect/respond:** **B:** revoke on replay, logout, reset, suspension or deletion as applicable. **A:** record a token-free session-security event and offer fresh login after revocation; signing-key compromise requires rotation and affected-session revocation.
- **Owner/stage:** backend + frontend during implementation; operations protects signing keys before deployment. **Acceptance:** V04. **Residual:** an active stolen bearer token or in-origin script can act until detection/revocation/expiry. Trace: REQ-SEC-001; Session/RefreshToken model.

#### M05 — Render untrusted data as inert text (T05)

- **Prevent:** **B:** escape message text and all user-controlled display fields; never use raw HTML rendering for capsule content. **A:** apply a restrictive Content Security Policy compatible with the selected Next.js build, without broad script exceptions; keep sensitive views free of unnecessary third-party scripts. CSP is defense in depth, not a substitute for safe rendering.
- **Detect/respond:** **A:** use sanitized script/CSP violation counters without sampled sensitive content; on a confirmed script execution path, disable that rendering path and revoke affected sessions.
- **Owner/stage:** frontend during implementation; backend supplies plain data; operations verifies headers before deployment. **Acceptance:** V05. **Residual:** HttpOnly protects cookie reads, not same-origin API actions; browser extensions/device compromise are not contained. Trace: REQ-SEC-003; REQ-OBS-001.

#### M06 — Validate writes and protect server-owned fields (T06)

- **Prevent:** **B:** allowlist writable fields; reject unknown/type-invalid fields; derive owner, lifecycle state, activation and release data on the server. Enforce all content/participant/policy limits, explicit date offsets and ALL/ANY semantics on activation and relevant commands. Honor If-Match/ETag on edits and ordered activation-count checks. **A:** use parameterized ORM/database operations and avoid constructing SQL, shell commands or templates from input; database credentials have no superuser/schema-management rights in normal runtime.
- **Detect/respond:** **A:** correlate repeated malformed/forbidden write counts without saving bodies. **B:** roll back invalid mutations; never convert validation/database failure into successful activation.
- **Owner/stage:** backend during implementation; operations verifies runtime database privileges before deployment. **Acceptance:** V06. **Residual:** a missed validation path or runtime compromise can still mutate authoritative state. Trace: REQ-FUNC-006/010/011/012/020, REQ-SEC-002; CapsuleWrite contract.

#### M07 — Bind approvals to the current activation (T07)

- **Prevent:** **B:** bind assignment, capsule, approver account and current activation inside the ordered transaction; owner self-approval fails. Enforce uniqueness per activation/assignment and activation/account. Edit/pause invalidates prior approvals; all designated active verified approvers must count, never silently drop a removed/suspended designation from the required set. An erased designation remains unsatisfied until owner replacement. **B:** confirmation explains persistent approval and no implicit reading right.
- **Detect/respond:** **A:** count stale/foreign assignment attempts using metadata. Reject stale submissions; legitimate users reload the current request rather than migrate their old approval.
- **Owner/stage:** backend + frontend during implementation. **Acceptance:** V07. **Residual:** current eligible approvers can collude or make a mistaken judgment; the service does not verify death/incapacity. Trace: REQ-FUNC-009/012/013/016; concurrency Flow 3.

#### M08 — Serialize security-sensitive lifecycle decisions (T08)

- **Prevent:** **B:** lock affected accounts in UUID order, then capsules, then activations/dependents; include required approver accounts for approval-based release. Revalidate lock-set membership and recompute eligibility under locks. Apply the same discipline to check-in, edit/pause, removal, deletion, suspension and release; safely retry aborted transactions. Commit unique release evidence and logical outbox rows with release. Transport dispatch cannot authorize it.
- **Detect/respond:** **A:** track unexpected duplicate-key/deadlock/retry exhaustion and blocked-work age without content. Retry only bounded safe transactions, re-read uncertain outcomes, and return failure/unknown outcome rather than claim success.
- **Owner/stage:** backend during implementation; operations observes contention before deployment. **Acceptance:** V08. **Residual:** a mutation path omitting the lock discipline breaks the invariant; successful check-in after release cannot undo release. Trace: REQ-FUNC-019/021/027/028; REQ-REL-002; concurrency shared rules and Flows 1–3.

#### M09 — Minimize secondary disclosure (T09)

- **Prevent:** **B:** role-specific serializers; no text in locked previews, errors, audit, broker tasks or generic capsule notices. Apply `Cache-Control: no-store` to credential and authenticated sensitive responses and exclude API/authenticated pages from shared proxy/Next.js caches (**A**, implementing the baseline no-shared-cache obligation). Never cache sensitive responses solely by URL. Redact authorization/cookie/reset data at every logging sink; enforce diagnostic TTL ≤30 days, audit ≤90 days, primary deletion ≤30 days and snapshot expiry ≤30 days from creation. Treat idempotency snapshots and drill copies as content, not harmless metadata. One-time email delivery is governed by M02/G2, not the generic-notice exemption.
- **Detect/respond:** **B:** seed synthetic canaries in text/passwords/tokens and inspect error reports, caches, audit, logs, mail and task payloads. **A:** if a leak is found, restrict the affected sink, remove reachable copies under retention rules, revoke exposed credentials and investigate access.
- **Owner/stage:** backend + frontend during implementation; operations verifies caches, sinks and lifecycle policies before deployment. **Acceptance:** V09. **Residual:** already read/copied content cannot be recalled; encrypted retained backups may contain deleted text for up to 60 days. Trace: REQ-SEC-002/003, REQ-COMP-001, REQ-OBS-001; data model §4.

#### M10 — Gate restore on reconciled evidence (T10)

- **Prevent:** **B:** restore/drill with public access and background evaluation closed. Load independent deletion, grant-removal and release evidence and establish publication coverage from outside the restored snapshot. Reconcile idempotently before reopening; retain unknown/missing affected state as inaccessible. Apply removals to the matching grant generation, preserve known release identity, and do not reconstruct absent text or generate fresh notices for an old release. Retain evidence until relevant snapshot expiry, independently of audit TTL.
- **Detect/respond:** **B:** expose failed/incomplete reconciliation to operators. **A:** record snapshot identity, evidence coverage and explicit gate result in a token/content-free restore report; keep the gate closed on uncertainty. Expire temporary restored copies on the source snapshot's original deadline, not a new 30-day clock.
- **Owner/stage:** backend implements reconciliation/gate; operations runs the isolated drill before deployment. **Acceptance:** V10 plus V17. **Residual:** data inside the 24-hour RPO can be lost; absent trustworthy external evidence may require prolonged unavailability. Trace: REQ-REL-001, REQ-COMP-001; data model §4.3.

### 4.2 Responses for remaining threats

These are actionable work even when their score falls outside the first ten. All are planned. A shared control is referenced rather than duplicated.

| Response / threat | Prevention: baseline B / addition A | Detection and response | Owner / stage; projected limit |
| --- | --- | --- | --- |
| M11 / T11 | **B:** CSRF token + exact allowed Origin on refresh/logout and every cookie-authenticated mutation; cross-origin login denied. SameSite is additional protection, not a replacement ([OWASP CSRF guidance](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)). **A:** restrict CORS to the actual origin, deny framing with CSP `frame-ancestors`, and document the CSRF bootstrap in G1. | Count rejected CSRF/origin attempts; reject without rotating/revoking/changing another session. | Backend + frontend / implementation; operations / pre-deployment headers. V11; valid in-origin script actions require M05. |
| M12 / T12 | **B:** only server UTC; committed warning followed by seven elapsed days; monitor time synchronization. **A:** stop automatic evaluation when the configured time-sync monitor reports unsynchronized/unhealthy time or a clock step; require operator verification before resuming. | Alert on monitor failure/clock change; investigate and revalidate due work, never fabricate earlier warning timestamps. This detects known faults, not every gradual or malicious skew. | Backend + operations / implementation and pre-deployment time-fault exercise. V12; a compromised host/time source can still cause early decisions. |
| M13 / T13 | **B:** private broker, identifier-only tasks, database recheck and idempotent handlers. **A:** accept only the chosen safe JSON task serializer, allowlist task types and validate ID/schema; no pickle/unsafe deserialization ([Celery security guidance](https://docs.celeryq.dev/en/stable/userguide/security.html)). Restrict producer/consumer credentials and unneeded broker ports. | Count rejected tasks and anomalous enqueue volume; isolate compromised broker credentials, then recover work from PostgreSQL. | Backend / implementation; operations / pre-deployment broker isolation. V13; JSON alone cannot stop a legitimate producer flooding tasks or a compromised worker. |
| M14 / T14 | **B:** request-size/rate limits, bounded worker batches/SMTP retries, durable recovery scans, no fail-open. **A:** apply total request/body/time/concurrency limits to incomplete drafts as well as activation; cap expensive auth/mail work so it cannot consume all interactive capacity. Verify owner check-in remains usable under the reference abuse load. Select numeric operational limits in G3. | Monitor authenticated read/check-in latency, saturation, 429s, pending-work age and scan progress. Restrict abusive sources/work, recover backlog from PostgreSQL; clearly report uncommitted check-ins. | Backend + operations / implementation and pre-deployment load exercise. V14; single-backend-VM sustained DoS remains High and can prevent check-in through grace. No automatic grace extension or synthetic check-in is added. |
| M15 / T15 | **B:** dashboard exposes only operational metadata; no message access or release override without independent participant grants; audited suspension/restoration/retry. **A:** named operator accounts, least-privilege dashboard/database/host access and restricted infrastructure login; separate application-admin credentials from host/backup credentials. | Review privileged changes; revoke compromised operator sessions/credentials and preserve independent evidence. | Backend / implementation; operations / pre-deployment privilege review. V15; root remains able to read/change live state. This confidentiality limit is retained, not claimed solved by audit. |
| M16 / T16 | **B:** encrypted volumes and all backup copies; separately controlled keys; secrets outside images/repo; no deployed default credentials. **A:** expose only proxy ingress, keep Mailpit local-only; disable Supabase Data API and restrict database roles, use non-root containers without Docker socket or unnecessary mounts/capabilities, scope DB/broker/backup credentials, pin and review runtime dependencies/images and patch known exploitable issues before deployment. | Inspect port/secret/key access and dependency reports; alert on unexpected privileged storage access. Isolate compromised host, rotate affected keys/credentials/sessions and recover only from trusted artifacts/evidence. | Operations + backend / pre-deployment and maintenance. V16; encryption does not protect a stolen snapshot plus its key, or live root access. |
| M17 / T17 | **B:** independent protected recovery records and watermark, fail closed if coverage cannot be established. **A:** separate record publication, restore-read and retention-delete permissions; use append-only/versioned evidence storage with restricted deletion and an independently checked coverage checkpoint. A checkpoint restored alongside the attacked data is insufficient. Verify rollback/missing-record detection, not just file integrity. | Compare independent checkpoint and record coverage at restore; alert on denied deletes, unexpected versions or gaps; keep access/evaluation closed. | Backend + operations / implementation and pre-deployment tamper drill. V17; a fully privileged attacker controlling evidence and its independent check can defeat it. |
| M18 / T18 | **B:** metadata-only correlated audit with 90-day expiry. **A:** prevent ordinary application/dashboard actors rewriting audit history; separate expiry/delete authority and sanitize structured log fields. Export privileged/security audit to a restricted off-host sink within the same retention limit. Audit is never release/removal authority. | Detect write/delete denials and unexpected evidence gaps; preserve restricted copies for investigation under existing retention. | Backend + operations / implementation and pre-deployment inspection. V18; audit cannot prove all actions of root controlling both producer and sink. |
| M19 / T19 | **B:** one email canonicalization policy: trim + case-insensitive identity matching; do not infer provider aliases. Require verified email and current grants, preserve removed opaque role tombstones, and require an explicit new grant UUID for re-invitation before release. **B:** review recipient emails and ALL/ANY summary before activation. | Test canonical collisions/deleted-address re-registration; investigate unexpected grant changes with opaque references. Deny old roles until an explicit authorized new grant exists. | Backend + frontend / implementation. V19; ownership of a mistyped/recycled mailbox or dishonest approvers remains outside identity proof. |
| M20 / T20 | **B:** HTTPS public deployment, no credential acceptance over HTTP, certificate validation and encrypted deployed SMTP. **A:** configure allowed hosts/trusted proxy headers and a fixed public link origin; enable HSTS after HTTPS validation. Local Mailpit plaintext SMTP remains isolated and never carries real user secrets. | Monitor TLS/certificate failures and reject invalid upstream certificates; repair transport without insecure fallback. Rotate credentials if exposed. | Operations + backend / pre-deployment transport inspection. V20; a compromised endpoint or mailbox is not protected by transport encryption. |

### 4.3 Release gates and unresolved design details

Implementation stage means before the corresponding feature is treated as complete. Pre-deployment means before using real messages/accounts on a public host. All applicable B obligations and A recommendations above must have evidence, or a documented deviation with an accountable team decision; this document does not assert that residual risks have already been accepted. Deployment gap D-01 remains open for the synthetic course demo, with a planned independent-sampling closure path in the [Monitoring & Alerting Model](monitoring-alerting-model.md); it does not waive content, authorization, TLS or recovery safeguards. Real mailboxes still require credential-email protection.

| Gap | Finding and required next design action | Owner / closure evidence |
| --- | --- | --- |
| G1 — Incomplete identity API detail | OpenAPI defines requesting password reset but not consuming the reset credential to change the password. The replacement-verification-email operation and CSRF token bootstrap are also not defined. Specify these contracts and token/Origin/error behavior before F1 implementation; preserve SRS revocation/TTL/anti-enumeration rules. | Backend + frontend; reviewed contract and V02/V11 fixtures. No endpoints are invented or edited by this document. |
| G2 — Credential-email handoff | Hashed one-time-token storage and identifier-only Redis tasks do not by themselves explain how a retryable mail worker obtains the credential link. Define a protected, short-lived delivery handoff and its purge/redaction rules; never repurpose generic notification/audit fields as a plaintext credential archive. | Backend + operations; design showing secret lifetime, permitted readers, retry behavior and deletion, then V02/V09 inspection. |
| G3 — Concrete deployment controls | [Deployment Model](deployment.md) selects Vercel/Supabase/OCI/Brevo, Caddy TLS, secret/key separation, recovery buckets and logging. The monitoring model adds R9 Grafana, initial time/resource thresholds and a proposed scoped read-only ops interface. Synthetic login and machine secrets require separate least-privilege handling; no message/admin permission is granted to the monitor. Exact ops contract, numeric edge/global/draft limits, time-fault configuration, IAM/checkpoint enforcement and deployed headers still need implementation and inspection. Preserve existing retention and the single-backend-VM limit. D-01 remains open pending independent probe/archive/privacy and full-month evidence. | Operations + backend; configuration inventory, ops authorization/secret checks and V09/V12–V18/V20 evidence. Service selection closes placement decisions, not deployed-control verification. |

T03 and T14 remain projected **High**: no application MFA and one-backend-VM availability leave material limits. Medium residual risks with impact 3 still require the listed controls. A release review must explicitly acknowledge mailbox trust, privileged plaintext access, human-approval trust, DoS/check-in exposure, backup remanence and possible RPO data loss. If those limits are unacceptable, reopen product/architecture decisions rather than silently adding E2EE, MFA, failover or grace changes here.

## 5. Validation and acceptance scenarios

**Every V-scenario below is Planned / Not executed.** Use synthetic identities, text and secrets. For future runs record threat/requirement IDs, build, environment, fixtures, steps, expected/actual result, date and sanitized evidence. A rendered diagram or a documentation check does not pass an application scenario.

| Test | Scenario and expected assertion | Trace |
| --- | --- | --- |
| V01 | Use owner A, unrelated B, recipient C, approver-only D and admin E against list/detail/content/mutation/notification IDs before and after release. Only the owner reads before release; only current eligible readers read afterward. Repeat a cached create/activate response after deletion/access loss: no cached text escapes. An old URL grants nothing. | T01; REQ-SEC-002; SC-12 |
| V02 | For verification and completed reset (after G1/G2), use correct, random, expired, replaced, reused, wrong-account and wrong-purpose tokens; race two consumers: exactly one succeeds. Compare reset TTL at/after one hour and verification at/after 24 hours. Valid reset revokes all prior sessions but leaves check-in, approvals, policy and suspension unchanged. Inspect handoff, URLs and logs for secret leakage. | T02; REQ-SEC-005; SC-01/03 |
| V03 | Five failed account/client attempts within 15 minutes trigger pair throttling; vary accounts, addresses and spoofed client/proxy headers to exercise IP/account/global limits. Legitimate users retain bounded access; nonexistent/existing public registration/reset and invalid login responses reveal no account-existence distinction in bodies, status or practical timing samples. Inspect salted adaptive hashes and password length boundaries. | T03; REQ-SEC-005; SC-01/02 |
| V04 | Race refresh, reuse a consumed token, forge signature/algorithm/type/session binding and test immediately at 15-minute/seven-day expiry boundaries. Rotating cannot extend absolute expiry. After logout/reset/suspension/deletion, previously valid access and refresh tokens fail. Inspect cookie flags and absence of tokens from localStorage/sessionStorage/URLs. Verify two-tab handling preserves server replay protection. | T04; REQ-SEC-001; SC-02 |
| V05 | Seed script/HTML/event-handler payloads in message, title, display name and error-reflected fields; view owner, recipient, approver and admin screens. All render as inert text, with no execution or outbound exfiltration. Inspect deployed CSP and test navigation/Next.js scripts still work. | T05; REQ-SEC-003; SC-20 |
| V06 | Submit owner/state/releasedAt overrides, unknown/nested fields, query payloads, oversized text, duplicate participants, owner-as-approver and malformed ALL/ANY policies. No forbidden mutation occurs. Check 20,000-code-point/10-participant/20-active limits, future date and explicit offsets; stale If-Match fails, two simultaneous activations from 19 active yield at most 20. Test every ALL/ANY truth-table row. | T06; REQ-FUNC-006/010/011/020; SC-04/07/08/11 |
| V07 | Approve A1, edit/pause and reactivate A2, then submit A1 or a different capsule/actor assignment: reject. Duplicate/concurrent A2 approval counts once. Under ALL with APPROVAL, one of two required approvals is insufficient; suspended/deleted/removed required approver is not silently excluded. Restored active approver behavior follows SRS; approver-only still cannot read. | T07; REQ-FUNC-016; SC-09/12 |
| V08 | Race release against check-in, pause/edit, account/capsule deletion, recipient removal and owner/approver suspension/deletion in both lock orders, including changing membership and a forced deadlock retry. The first committed restriction governs the next decision/read. Check-in first resets inactivity and clears warnings while preserving dates/approvals; release first stays released. Duplicate tasks yield one release and one logical notice per event/recipient/channel. No post-deletion reads. | T08; REQ-FUNC-019/021/027/028; SC-10/11/14/15 |
| V09 | Seed unique synthetic text/password/token canaries. Inspect proxy/API/worker/error/audit output, locked previews, SMTP notices, Redis tasks, anonymous responses and shared/browser caches for prohibited copies; only authorized content and required credential email/handoff may contain their respective secrets. Two accounts fetching the same URL cannot share cached content. Advance cleanup clocks: primary ≤30 days, snapshots ≤30 days from creation, diagnostics ≤30 days and audit ≤90 days; idempotency copies disappear on deletion. | T09; REQ-SEC-003; REQ-COMP-001; REQ-OBS-001; SC-15/16/20 |
| V10 | Restore snapshots before deletion, role removal and release, including a crash between DB commit and evidence publication. Public access and evaluation remain gated until independent coverage and reconciliation are established. Deleted rights stay removed, new grant generations survive old removal markers, known releases do not emit new logical notices, absent/uncertain content stays inaccessible. A drill copy keeps the source snapshot's expiry. Record recovery-point age and timed RTO against the ≤24-hour targets without asserting zero loss. | T10; REQ-REL-001; REQ-COMP-001; SC-15/17 |
| V11 | From a foreign origin or with missing/invalid CSRF/Origin, attempt login, refresh, logout and every cookie mutation: reject without changing the victim's state. Verify the documented bootstrap works from the real origin and that framing/CORS cannot expose sensitive responses or trigger framed confirmations. | T11; REQ-SEC-003; SC-02/20 |
| V12 | Change client clock: eligibility unchanged. Freeze server time immediately before/at DATE; delay warning creation across an outage: still seven full elapsed days from committed warning. Under ANY, DATE can release while another condition is pending. Inject a time-sync-monitor failure/clock step: evaluation stops and alerts until operator verification; no backdated warning. | T12; REQ-FUNC-015/017/018/020; SC-08/10 |
| V13 | Deny unauthorized broker connections; publish unknown task types, invalid IDs/schema and unsafe content types: reject safely. Replay valid stale/deleted task IDs: recheck current DB state and produce no unauthorized release/mail. Lose Redis and recover from PostgreSQL; the lease or queue is never authority. | T13; REQ-REL-002; REQ-SEC-002; SC-11/17/20 |
| V14 | Flood auth, draft creation, large bodies and mail/evaluation tasks on the reference host. Confirm bounded work, 429/Retry-After when possible, no retry storm, progress alerts and usable legitimate check-in within the tested load envelope. Uncommitted/timed-out check-in never shows success. After recovery, overdue processing preserves existing seven-day grace rules; sustained overload is recorded as a remaining limit, not a passed availability guarantee. | T14; REQ-PERF-001/002; REQ-AVAIL-001; REQ-OBS-001; SC-17/18 |
| V15 | A dashboard admin without a separate participant grant cannot read text, change release policy or force release. Suspension pauses owned ACTIVE capsules and clears approvals/warnings; restoration never auto-activates. Released content remains available to other eligible readers. Verify restricted infrastructure access independently; demonstrate root plaintext access as the declared limit, not an unexpected promise violation. | T15; REQ-FUNC-026/027; REQ-SEC-002; SC-14/20 |
| V16 | Inspect external port exposure, Mailpit isolation, container privileges/mounts, runtime DB/broker rights, secret/image/repository contents, dependency/image versions and exploitable findings. Prove volume/backup encryption and distinct key access, then perform encrypted off-host restore without plaintext repo/log artifacts. Stolen backup-read credentials alone must not supply its decryption key. | T16; REQ-SEC-004; REQ-MAINT-001; SC-20 |
| V17 | Using publication, read and retention roles separately, attempt unauthorized evidence deletion/overwrite and rollback of a marker/checkpoint. Missing versions/coverage or an older watermark must fail the independently checked restore gate. Test incomplete publication after a committed action; neither a valid snapshot nor an intact but incomplete file is sufficient to reopen. | T17; REQ-REL-001; REQ-COMP-001; SC-15/17 |
| V18 | Dashboard/runtime actors cannot edit historical audit rows or inject structured events via line breaks in user data. Authorized expiry removes audit after 90 days while still-required recovery evidence survives. Restricted off-host security audit excludes canaries and reveals privileged-event gaps without becoming authorization state. | T18; REQ-FUNC-029; REQ-OBS-001; SC-16 |
| V19 | Register/invite with case/whitespace variants: one canonical identity. Provider alias forms are not automatically merged. Delete an account and register its email again: no old recipient/approver rights return. Explicit re-invitation before release creates a new grant generation; release freezes the participant set. UI shows the reviewed canonical destination and correct ALL/ANY summary. | T19; REQ-FUNC-008/009/023/028; SC-06/12/15 |
| V20 | HTTP credential submission is not processed; HTTPS routing and certificate verification work; invalid certificates/SMTP TLS fail without plaintext fallback. Host/proxy-header poisoning cannot change credential-link origin. Check HSTS after HTTPS validation and keep local/demo SMTP exceptions isolated. | T20; REQ-SEC-003/004; SC-20 |

### 5.1 Documentation acceptance and maintenance

- All three Mermaid DFDs parse and render; exchanges F1.1–F1.10, F2.1–F2.10 and F3.1–F3.11 and boundaries TB1–TB6 match their descriptions. Browser-facing response arrows labelled “Via proxy” abbreviate the reverse route; they do not bypass TLS/proxy authorization.
- All 20 threat IDs have a response and a planned V-test. T01–T10 contain prevention, detection/response, owner, stage, acceptance and residual limits. Recompute scores and top-ten selection using §3.1, including High T14/T19.
- Review role separation, ALL/ANY, seven-day grace, commit-order races, SMTP independence and recovery retention against source documents. All local file/anchor links resolve; README exposes this document; `git diff --check` passes.
- Record document validation separately from application/security/deployment evidence. No V-test becomes “passed” from static review, successful diagram rendering or the existence of a requirement.
- Revisit this model when adding files, changing identity/session/participant/release behavior, changing deployment/keys/recovery storage, or after an incident. Preserve threat IDs; rerate changed exposure and review residual-risk decisions before public use.

### 5.2 Documentation validation record — 2026-12-03

- All three DFDs parsed and rendered with Mermaid in headless Chrome; screenshots were visually reviewed and rendered labels had no detected overflow.
- Local README/model links resolved. Checks confirmed 20 unique threat IDs, 20 response/test mappings, consistent risk arithmetic and top-ten ranking, sequential exchange IDs, existing SRS requirement/scenario references and consistent Markdown tables/fences.
- These are documentation checks only. V01–V20 and the proposed deployment controls remain Planned / Not verified.

No application code, API/schema changes, PDF export or penetration test is delivered by this document. Its principal remaining risks are privileged plaintext access, mailbox/password compromise and single-backend-VM DoS; controls and projected reductions require implementation and evidence.

### Deployment-baseline review: 2026-12-03

Provider trust boundaries were reviewed for Vercel routing/caches/forwarded headers, Supabase network/TLS/roles and Data API exposure, OCI VM/evidence permissions and Brevo sender/credential-mail handling. Threat IDs and ordinal scores remain unchanged: the new placement still permits the stated consequences, and no measured control improvement justifies lowering them. T16 and T20 now explicitly include the cross-provider database path. Validation remains static documentation review; V01-V20 are not executed.
