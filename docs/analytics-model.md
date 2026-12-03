# Dead Drop: Analytics Model

**Status:** Planned product analytics for the course MVP; no collection, measurements, or application behavior has been implemented or verified.

**Date:** 2026-12-03

This model defines 15 functional metrics, a compact event dictionary, and two conversion funnels for the [SRS](srs.md). It follows the existing [data model](data-model.md), [security model](security-model.md), and [REST contract](api/openapi.yaml). It specifies what the team needs to measure, without selecting an analytics vendor, SDK, storage architecture, or dashboard.

## 1. Product questions and measurement conventions

The model measures two independent outcomes:

1. **Author activation:** Does a newly registered person activate a first capsule within seven elapsed days?
2. **Recipient value:** Is a released capsule's text displayed to its intended recipient within 30 elapsed days of release?

These outcomes have different populations and clocks. A capsule waiting for its scheduled release, potentially for years, is not a failed recipient conversion. Activation is not release; release is not email delivery; SMTP acceptance is not inbox delivery; displaying text is not proof that a person read or understood it.

### 1.1 Counting and time

- Use server UTC for committed outcomes, cohort starts, deadlines, and report dates. An elapsed day is 24 hours. A window includes its start and ends immediately before `start + duration`.
- Counts cover events occurring in the reporting period. Conversion metrics group entrants by the UTC date of their first qualifying entry event and follow that cohort for the specified window. Offer daily and monthly summaries.
- A percentage is `100 × qualifying distinct units / eligible distinct units`. Display the numerator and denominator with it. A zero denominator is **N/A**, not 0%.
- A cohort is mature only when every entrant has completed its observation window. Report immature cohorts as **still observing**; do not mix their provisional rates with mature rates.
- Distinguish the counting unit: account, capsule, activation, approval assignment, warning cycle, logical notification, or recipient grant. Never substitute page views or transport attempts for distinct units.
- Test/demo accounts, synthetic monitoring, and administrator-only operations are excluded from product metrics. Tag them at collection through trusted application configuration. An administrator acting as an ordinary participant is measured under that participant role.
- Role is contextual, not a permanent account category. An account may own one capsule, receive another, and approve a third. Multiple browser sessions do not create new people.
- Report invalidation, pause, suspension, deletion, and access removal as separate non-completion reasons when known; do not silently remove these entrants to improve conversion. A later successful completion still counts if it meets the metric's window and authorization rules.

### 1.2 Dimensions

Apply only dimensions relevant to a metric. Store categories rather than unnecessary precise values.

| Dimension | Allowed interpretation |
| --- | --- |
| Cohort/report date | UTC day or month of the entry event or measured action. |
| Role in action | OWNER, RECIPIENT, APPROVER; administrative activity is excluded as above. |
| Policy | Selected condition set drawn from DATE, APPROVAL, INACTIVITY, plus ALL or ANY. A single condition has the same meaning under either operator; group it as SINGLE in comparisons. |
| Participant count | Separate recipient and approver buckets: 0, 1, 2–5, 6–10. Zero applies only where configuration may be incomplete. |
| Activation kind | First activation of that capsule versus reactivation. This is separate from an account's first activation in M06. |
| Entry point | EMAIL, IN_APP_NOTIFICATION, DASHBOARD, OTHER, UNKNOWN for recipient UI events; no full referrer or URL. |
| Notification | Kind and EMAIL/IN_APP channel; M13 uses EMAIL only. |
| Result | Allowlisted domain error code or controlled lifecycle/non-completion reason; no free-text error body. |
| Client | MOBILE, TABLET, DESKTOP, UNKNOWN and browser family for UI events; no full user-agent string or fingerprinting. |

Policy and participant dimensions describe the configuration at the measured event, not a later edited configuration. For cross-step comparison, use the same entrant population and dimensions captured at entry; a later successful policy may be shown separately but cannot redefine the original denominator.

## 2. Functional metric catalogue

The table contains exactly 15 primary metrics. Funnel step counts and elapsed-time summaries are views of these metrics and their events, not additional primary metrics. No target conversion percentages are asserted before a baseline exists.

| ID / metric | Product question | Definition, formula, and unit | Period / cohort | Dimensions | Source events / authority | Functional requirements |
| --- | --- | --- | --- | --- | --- | --- |
| **M01 — New accounts** | How many people start using Dead Drop? | Count distinct accounts actually created. A duplicate registration response is not a new account. Unit: account. | Creation date in report period. | Date. | `account_registered`; committed Account. | [REQ-FUNC-001](srs.md#req-func-001-register-an-account) |
| **M02 — Email verification conversion** | Do new users establish a usable identity? | New accounts verified within seven days / new accounts. Unit: account; percentage. | Registration cohort; seven days. | Cohort date. | `account_registered`, `email_verified`; committed verification. | [REQ-FUNC-002](srs.md#req-func-002-verify-email-ownership) |
| **M03 — Draft creation** | Are verified users beginning capsule preparation? | Count distinct new capsule IDs and distinct authors who created them. Repeated saves do not create more drafts. Units: capsule and account, displayed separately. | Creation date in report period. | Date, owner role. | `draft_created`; committed Capsule creation. | [REQ-FUNC-005](srs.md#req-func-005-create-and-save-a-draft) |
| **M04 — Recipient configuration conversion** | Are authors choosing an audience? | New drafts with at least one successfully saved recipient within seven days / new drafts. Configuration supplied at initial creation also qualifies. Unit: capsule; percentage. | Draft-creation cohort; seven days. | Cohort date, recipient bucket at first qualifying save. | `draft_created`, `recipients_saved`; committed grants. | [REQ-FUNC-008](srs.md#req-func-008-designate-recipients) |
| **M05 — Policy preview conversion** | Do authors review their release rules? | New drafts with a policy-summary UI view within seven days / new drafts. Count a capsule once. A preview does not prove understanding or activation. Unit: capsule; percentage. | Draft-creation cohort; seven days. | Cohort date; preview policy as a numerator breakdown. | `draft_created`, `policy_previewed`; UI signal. | [REQ-FUNC-010](srs.md#req-func-010-configure-and-preview-release-policy) |
| **M06 — First activation conversion** | Does a newcomer reach an actionable capsule? | New accounts with at least one committed capsule activation within seven days of registration / new accounts. Count each account once, even if several capsules activate. Unit: account; percentage. | Registration cohort; seven days. | Cohort date; successful policy and participant buckets as numerator breakdowns. | `account_registered`, successful `activation_result`; committed Activation. | [REQ-FUNC-011](srs.md#req-func-011-activate-a-capsule) |
| **M07 — Activation rejection rate** | What prevents authors from activating? | Logical activation submissions rejected by server validation, authorization, or state checks / submissions with a conclusive server success or rejection. Unit: logical submission; percentage. Unknown/network/5xx outcomes are reported separately, not as rejection. | First server decision date in report period. | Error code, policy where available, participant buckets, activation kind. | `activation_result`; API decision, deduplicated by submission. | [REQ-FUNC-006](srs.md#req-func-006-enforce-content-and-capacity-limits), [011](srs.md#req-func-011-activate-a-capsule) |
| **M08 — Release-policy usage** | Which release mechanisms do authors choose? | Distinct successful activations in each exact condition-set/operator group / all successful activations. Unit: activation; distribution. Each activation belongs to one group. | Activation date in report period. | Condition set, SINGLE/ALL/ANY, participant buckets, activation kind. | Successful `activation_result`; validated activation configuration. | [REQ-FUNC-010](srs.md#req-func-010-configure-and-preview-release-policy), [013](srs.md#req-func-013-pause-and-reactivate), [020](srs.md#req-func-020-combine-selected-conditions) |
| **M09 — Approval completion conversion** | Do trusted people respond to requests? | Distinct activation/approver-assignment pairs approved within 30 days and before activation invalidation / pairs requested. Unit: pair; percentage. A request can exist before registration. Invalidation is a separate outcome, not a denominator exclusion. | Request cohort; 30 days. | Cohort date, policy, approver bucket, invalidation reason. | `approval_requested`, `approval_recorded`, `activation_invalidated`; committed requests and Approval. | [REQ-FUNC-009](srs.md#req-func-009-designate-independent-approvers), [016](srs.md#req-func-016-collect-all-designated-approvals) |
| **M10 — Warning-to-check-in conversion** | Do inactivity warnings prompt a protective check-in? | Distinct warning cycles cleared by a committed explicit check-in before `warning_started_at + 7 days` / committed warning cycles. The capsule must still be active when cleared. Unit: warning cycle; percentage; also show distinct responding owners. | Warning-creation cohort; seven days. | Cohort date, policy, non-completion reason. | `inactivity_warning_created`, `check_in_recorded`; warning ID and committed reset result. | [REQ-FUNC-017](srs.md#req-func-017-track-owner-inactivity), [018](srs.md#req-func-018-warn-and-grant-inactivity-grace), [019](srs.md#req-func-019-perform-account-wide-check-in) |
| **M11 — Paused capsules** | How often do authors stop evaluation? | Count distinct capsules transitioning ACTIVE → PAUSED through an explicit owner pause or edit. Show each reason separately; count a capsule once in the overall period total even if paused repeatedly. Suspension pauses are separate lifecycle context. Unit: capsule. | Pause date in report period. | Date, EXPLICIT_PAUSE/EDIT reason, policy, activation kind. | `activation_invalidated`; committed pause transition and cause. | [REQ-FUNC-012](srs.md#req-func-012-edit-before-release), [013](srs.md#req-func-013-pause-and-reactivate) |
| **M12 — Released capsules** | Are capsules reaching their intended release state? | Count distinct committed releases by capsule. Duplicate workers and restored/replayed events do not add releases. Unit: capsule. Also derive the recipient-grant entry population for F2 from the same release. | Release date in report period. | Date, policy, participant buckets. | `capsule_released`; stable ReleaseEvent. | [REQ-FUNC-015](srs.md#req-func-015-evaluate-scheduled-datetime), [016](srs.md#req-func-016-collect-all-designated-approvals), [017](srs.md#req-func-017-track-owner-inactivity), [018](srs.md#req-func-018-warn-and-grant-inactivity-grace), [020](srs.md#req-func-020-combine-selected-conditions), [021](srs.md#req-func-021-commit-release-atomically) |
| **M13 — SMTP acceptance rate** | Are generic product notices accepted by the email service? | Distinct logical EMAIL notifications currently ACCEPTED / those currently ACCEPTED or FAILED in the selected creation cohort, as of report time. Unit: logical notification; percentage. Show PENDING/IN_FLIGHT and SUPPRESSED counts alongside the rate. Retries do not add notifications. | Notification-creation cohort; as-of snapshot, provisional while work is unfinished. | Cohort date, invitation/approval/warning/release kind, terminal status, retry cycle. | `email_status_changed`; Notification and EmailAttempt state. Exclude credential emails and ACCOUNT_NOTICE. | [REQ-FUNC-024](srs.md#req-func-024-create-email-and-in-app-notices), [025](srs.md#req-func-025-retry-and-expose-email-failures) |
| **M14 — Recipient opening conversion** | Do intended recipients arrive after release? | F2 recipient grants with a qualifying capsule-screen opening within 30 days / F2 entry grants. Unit: capsule/recipient-grant pair; percentage. Opening before release does not qualify. | Release cohort; 30 days. | Cohort date, policy, self-recipient flag; entry point and client for observed openings. | `recipient_release_available`, `recipient_capsule_opened`; server-enriched UI signal. | [REQ-FUNC-007](srs.md#req-func-007-show-participant-dashboards), [022](srs.md#req-func-022-retrieve-released-content), [030](srs.md#req-func-030-explain-current-status-and-history) |
| **M15 — Recipient text-display conversion** | Does the recipient reach the message itself? | F2 grants with a qualifying UI text display within 30 days / F2 entry grants. Unit: capsule/recipient-grant pair; percentage. A successful content API response alone does not qualify. | Release cohort; 30 days. | Same entry dimensions as M14; entry point and client for observed displays. | `recipient_content_served`, `recipient_text_displayed`; authorized API success followed by UI display. | [REQ-FUNC-022](srs.md#req-func-022-retrieve-released-content) |

Breakdowns available only after completion, such as browser or successful activation policy, describe observed outcomes. They cannot be used as if the same property were known for non-converters. Show UNKNOWN where appropriate rather than assigning a guessed browser or policy to missing actions.

M09 measures an approval action, not whether all approvals currently satisfy release. Later suspension can make an approval ineligible without undoing the historical action. M13 is explicitly an as-of state measure: an administrator retry can move a FAILED notification back to pending and later ACCEPTED. Freeze monthly values only with their calculation timestamp and unfinished counts; do not average percentages across dates or sum notification-cycle totals.

## 3. Event dictionary and source rules

### 3.1 Common event envelope

Each event needs a stable `event_id`, `event_name`, `source` (SERVER or UI), `occurred_at`, server `received_at`, and only the applicable opaque references: `account_ref`, `capsule_ref`, `activation_ref`, `recipient_grant_ref`, `approver_assignment_ref`, `warning_event_ref`, `notification_ref`, or logical `submission_ref`. Include the relevant allowlisted dimensions from §1.2 and a correlation reference when needed for diagnosis.

Use application UUIDs as opaque references in the restricted first-party analytical dataset; these are **pseudonymous, not anonymous**. Do not export canonical email or hash it into an alternative analytics identity. The trusted backend resolves verified identity to existing recipient/approver relationships and enriches events with their opaque references. An unregistered invitee is represented by the grant or assignment ID; later verification binds actions to that relationship without exporting the email. No anonymous pre-registration browsing profile is needed for either funnel.

SERVER event time is the authoritative commit/decision time. For UI events, use server receipt time for window membership and retain sequence/correlation within the page opening; browser clocks cannot move a conversion across a deadline. Delayed receipt can undercount a boundary conversion and must be reported as a collection limitation. UI events remain client signals, not trusted proof of authorization or human reading.

| Event | Emit only when | Required event-specific references / attributes | Source and deduplication key | Metrics |
| --- | --- | --- | --- | --- |
| `account_registered` | A new Account commits; not merely when the enumeration-safe registration endpoint responds. | `account_ref`. | SERVER; account ID. | M01, M02, M06 |
| `email_verified` | That account first becomes verified. Replacement links and repeat requests do not add events. | `account_ref`. | SERVER; account ID. | M02, F1 |
| `draft_created` | A new draft commits; not every save. | Owner `account_ref`, `capsule_ref`. | SERVER; capsule ID. | M03–M05, F1 |
| `recipients_saved` | A draft's saved recipient set is nonempty, including at creation. | Owner, capsule, capsule version, recipient bucket. | SERVER; capsule ID/version. | M04 |
| `policy_previewed` | The owner is shown the rendered policy summary for a saved capsule. | Owner, capsule/version, policy, page-opening ID. | UI; page-opening ID/capsule/version. | M05 |
| `activation_result` | A logical submission has a committed activation or conclusive rejection. Record unknown outcomes separately for coverage. | Owner, capsule, submission, outcome, error code if rejected; activation ID and configuration if successful. | SERVER; submission reference; successful state also unique by activation ID. | M06–M08, F1 |
| `approval_requested` | A logical request for one designated assignment and activation commits, independently of email attempts. | Capsule, activation, assignment, policy, approver bucket. | SERVER; activation ID/assignment ID. | M09 |
| `approval_recorded` | An eligible approver's approval commits. | Account, capsule, activation, assignment. | SERVER; activation ID/assignment ID. | M09 |
| `activation_invalidated` | An active evaluation is invalidated by pause, edit, suspension, or deletion. | Capsule, activation, reason, prior policy; actor role when applicable. | SERVER; activation ID. | M09, M11; non-completion context |
| `inactivity_warning_created` | An in-app warning commits and starts the seven-day grace period. | Owner, capsule, activation, warning event ID, policy. | SERVER; warning event ID. | M10 |
| `check_in_recorded` | An explicit account-wide check-in commits. Login and browsing never qualify. | Owner, check-in action ID; references to warning cycles actually cleared. | SERVER; check-in action ID; distinct warning IDs for M10 attribution. | M10 |
| `capsule_released` | The unique release commits, with its original time and activation. | Capsule, activation, release event ID, validated policy, participant buckets. | SERVER; release event ID/capsule ID. | M12 |
| `recipient_release_available` | That release has a non-dismissed, non-removed recipient grant. This is a derived grant-level projection of release, not a notification delivery. | Capsule, activation, release event ID, grant, release time, policy, self-recipient flag. Account reference is optional. | SERVER; release event ID/grant ID. | F2 entry, M14, M15 |
| `email_status_changed` | A generic product EMAIL notification changes state, including an administrator retry. | Notification, kind, creation time, status, retry cycle, terminal time if any, controlled failure code. | SERVER; notification ID/state-transition sequence; retries update one logical notification. | M13 |
| `recipient_capsule_opened` | An authenticated recipient opens the capsule screen after release, through any entry point. A locked pre-release visit does not qualify. | Account, capsule, grant, release event ID, page-opening ID, entry point, client categories. | UI enriched by SERVER; page-opening ID/grant ID. | M14, F2 |
| `recipient_content_served` | The existing recipient-content API successfully authorizes and returns released text. | Account, capsule, grant, release event ID, response correlation reference. Never the response body. | SERVER; response correlation reference. | Validation of M15; F2 diagnosis |
| `recipient_text_displayed` | The released text is rendered in the active page after that authorized response. Background fetching or an error screen does not qualify. | Account, capsule, grant, release event ID, page-opening ID, matching response correlation reference, entry point, client categories. | UI enriched by SERVER; page-opening ID/grant ID. | M15, F2 |
| `participation_changed` | Suspension/restoration, account/capsule deletion, or grant dismissal/removal commits. | Applicable opaque account/capsule/grant references and controlled reason. No deleted content snapshot. | SERVER; committed action ID and affected reference. | Non-completion reasons; deletion handling |

These are analytical event names and internal metadata, not additions to the public REST schema. UI collection transport and storage are implementation decisions outside this document; collection must respect the [security model's sensitive-page restrictions](security-model.md). No third-party script is required on verification, recovery, or capsule-content pages.

### 3.2 Reliability and correctness

- Emit successful domain outcomes from committed application state. A queued task, optimistic button state, HTTP registration acknowledgement, or SMTP attempt is insufficient. Do not emit a successful activation or release from a transaction that rolled back.
- Reuse existing domain identities for deduplication. Delivery retries retain the same analytical event ID; worker reruns resolve to the same release, activation, approval, or logical notification. A fresh reactivation is a new activation, not a duplicate.
- For M07, derive an opaque submission reference from the authenticated account, existing idempotency context, and canonical request fingerprint; never export raw keys or request bodies. Same-key/same-request transport retries share a submission. Corrected input is a new submission. The future first-party client must use the existing `Idempotency-Key` support for activation; requests without a stable submission identity are a separate unclassified count, excluded from the logical-submission rate with coverage reported.
- A retry after an uncertain response may eventually reveal one committed success. Reconcile that logical submission to success; do not count an intermediate network failure as a rejection. Audit, API, and UI copies of the same outcome are not separate conversions.
- Grant matching and current authorization remain server responsibilities. Do not trust a browser-supplied account, role, grant ID, or timestamp to establish eligibility. A UI display qualifies only with the matching successful recipient-content response and the same authenticated participant context.
- A single account-wide check-in can clear several capsule warnings. M10 counts each affected warning once and the owner once in its separate owner count. A new warning cycle receives a new warning event ID even within the same activation.
- Keep product analytics distinct from the operational audit. Existing Account, Capsule, Activation, Approval, ReleaseEvent, and Notification state defines domain facts; the 90-day AuditEvent stream is not a release ledger. Do not reconstruct missing historical conversions from mutable current state or pretend expired records mean zero activity.
- Report collection gaps, unmatched displays, and missing UI signals as unknown coverage. Analytics failure must not prevent domain actions or change access rules. Recovery may backfill only outcomes whose identity and original time are established, without generating new release/notification work.

## 4. Conversion funnels

Both funnels use ordered, non-consecutive steps: unrelated intervening actions do not break a path. Retain distinct entrants at each step and choose the earliest qualifying ordered completion per entrant. Equal server timestamps from the same committed action are permitted where logical ordering is established; an identifier's sort order is not a substitute for causality.

For each funnel show: entrant count, count at each step, step conversion `N(next) / N(previous)`, overall conversion `N(final) / N(entry)`, and step drop-off `1 − step conversion`. Show median and 90th-percentile elapsed time between steps and end to end **among completers**, labelled as such. Never present these durations as the waiting time for people who have not completed.

### 4.1 F1 — Registration to first activated capsule

```mermaid
flowchart LR
    A[Account created] --> B[Email verified]
    B --> C[Draft saved]
    C --> D[First capsule activated]
```

| Step | Qualifying event | Metric view | Counting rule |
| --- | --- | --- | --- |
| 1 | `account_registered` | M01 | One entrant per new account at registration time. |
| 2 | `email_verified` | M02 | Same account, after registration and before the seven-day deadline. |
| 3 | `draft_created` | M03, projected to distinct accounts | At least one draft created by that verified account within the registration window. |
| 4 | Successful `activation_result` | M06 | At least one of those drafts activates within the same window. |

**Clock:** Seven elapsed days from registration, not seven days per step. All new accounts enter; failure to verify remains visible in the denominator. A person's first successful activation is the endpoint, even if it is not their first-created draft. Steps 3 and 4 must refer to the same capsule for a completed path. For an account with several drafts, step 3 uses its earliest qualifying draft; final conversion may use another qualifying draft, and the draft-to-activation duration uses the draft that actually activated.

M04 and M05 explain preparation difficulties but are not mandatory ordered funnel steps: recipients may be supplied at draft creation, and the policy can be previewed at different points. Successful API activation remains the authoritative outcome even if a UI preview event is lost.

Report unmet steps and known reasons, such as activation validation errors, separately. Pause or deletion after a successful activation does not erase this historical conversion; an activation that never committed never counts. Repeated saves, retries, multiple tabs, and later reactivations do not add people.

### 4.2 F2 — Released recipient access to text display

```mermaid
flowchart LR
    A[Released for recipient grant] --> B[Recipient opens capsule]
    B --> C[Text displayed]
```

| Step | Qualifying event | Metric view | Counting rule |
| --- | --- | --- | --- |
| 1 | `recipient_release_available` | Grant-level entry population derived from M12 | One entrant per released capsule/non-removed recipient grant. |
| 2 | `recipient_capsule_opened` | M14 | Matching recipient context opens the screen after release within 30 days. |
| 3 | `recipient_text_displayed` matched to `recipient_content_served` | M15 | Text is displayed after an authorized response in a qualifying opening, within the same 30-day window. |

**Clock:** Thirty elapsed days from committed release, independent of the invitation date, email acceptance, registration, or first visit. Include grants whose intended person has not registered or verified yet. Here, an eligible entry means an existing, non-dismissed, non-removed grant at release; it does not bypass the active-account and verified-identity gates needed to read. A suspended participant remains a known impediment, not a successful access.

The cohort is fixed at release. A later removal, dismissal, deletion, or suspension is a separate non-completion reason; it does not retrospectively remove the entrant. Previously completed authorized displays remain historical completions, subject to privacy deletion rules. Already removed/dismissed grants do not enter. The released recipient set cannot be edited, so no later re-invitation creates a second entry for that release.

The counting key is capsule plus recipient-grant ID, not notification, email attempt, session, or account alone. One capsule with three recipients can have three entrants and different outcomes. A recipient account that registers after release is matched by the trusted backend to the existing grant. An owner reading through their ownership permission is excluded. An owner who is also a designated recipient can enter only through the recipient permission path, marked `self_recipient`; show non-self recipients as the default product-value view and the self-recipient segment separately.

Direct links and dashboard openings are equally valid; no mandatory notification click, inbox, or overview page is inserted. A visit before release does not satisfy step 2. Multiple openings count once; a display in a later opening still qualifies. The open-to-display duration uses the opening that produced the display, while release-to-display uses the original release time. A 200 response with no UI display, a background prefetch, a locked error, or SMTP acceptance never satisfies step 3.

## 5. Privacy, retention, and reporting limits

These analytical policies extend the existing [retention model](data-model.md#4-data-retention-policy), without extending its content-retention deadlines or claiming legal compliance. They support [REQ-FUNC-014](srs.md#req-func-014-delete-an-owned-capsule), [023](srs.md#req-func-023-manage-invitation-dismissal-and-access-removal), [028](srs.md#req-func-028-delete-an-account), [REQ-COMP-001](srs.md#req-comp-001-bounded-retention-and-deletion-safety), and [REQ-OBS-001](srs.md#req-obs-001-privacy-preserving-observability).

| Data class | Limit and handling |
| --- | --- |
| Detailed product events and identity links | At most 90 elapsed days from the original event time, including late/backfilled events. Restricted to team members authorized to analyze product metadata. They do not grant message access. |
| Account/capsule-linked deletion | Remove related detailed events, enrichment links, cached reports, and exports no later than 30 elapsed days after account/capsule deletion. Removing a recipient's access immediately prevents subsequent matching/display qualification; it cannot erase a message already seen. Any retained historical metadata remains under the 90-day bound. |
| Monthly aggregates | Keep at most 12 calendar months from the end of the cohort/report month. Store counts, numerator/denominator, approved categorical dimensions, and aggregate durations; no event, account, capsule, activation, assignment, grant, or notification IDs. Keep reports team-restricted; small groups are not assumed anonymous or safe to publish. |
| Backups and secondary copies | Apply the existing maximum 30-day snapshot expiry and deletion-safe restore reconciliation. Do not introduce an analytics export or backup that becomes an indefinite copy of detailed events. |

Never collect message/title text, email addresses or email hashes, passwords, bearer/refresh/verification/recovery tokens, raw idempotency keys, raw request/response bodies, email bodies, IP addresses, full URLs/referrers, or full user agents into this dataset. Use an allowlist for dimensions and error codes. Operational audit, diagnostics, and recovery records retain their own purposes and limits; analytics must not become an alternative content archive or recovery authority.

Monthly cohort aggregates are finalized after the observation window closes. Before detailed events expire, retain the resulting counts and duration summaries rather than identifiers. Recalculate affected available aggregates when privacy deletion removes contributions; remove dependent dimension cells or duration summaries if they cannot be corrected reliably. Suppress a tiny residual cell rather than retaining an identifiable individual contribution. Reports may therefore change after deletion and must state their calculation time and available coverage. Aggregate expiry must not be extended by recalculation or copying.

The 90-day detail window is not a limit on capsule lifetime. A release years after creation starts a fresh recipient cohort with its own release events. Reports outside available historical coverage must show **unavailable**, not zero, and must not rebuild long-term personal journeys from retained domain content.

## 6. Model validation and worked scenarios

These are documentation examples and planned implementation acceptance cases, not live results. Example counts are synthetic. Future collection must satisfy the event and authorization rules before a measured conversion can be trusted.

### 6.1 Worked funnel counts

**F1 mature cohort:** Ten accounts register. Eight verify, six create a draft, and four activate a qualifying capsule before day 7. Step counts are `10 → 8 → 6 → 4`; step conversions are `80%`, `75%`, and `66.7%`; overall conversion is `40%`. A person who created three drafts still contributes one person at step 3. An activation at exactly `registration + 7 days` falls outside this window.

**F2 mature cohort:** Two released capsules each have three non-self recipient grants. Four of the six grants have a qualifying screen opening, three have an authorized text display, and one of the opened recipients only has an API success with no display event. Step counts are `6 → 4 → 3`; step conversions are `66.7%` and `75%`; overall conversion is `50%`. M12 remains two released capsules, not six. Duplicate display events do not increase the three completions.

**Immature cohort:** At day 3, an account without activation is still observing, not a finalized seven-day failure. At release + 10 days, a recipient without display remains in the provisional cohort; the 30-day rate is not final.

### 6.2 Acceptance scenarios

| Scenario | Expected result |
| --- | --- |
| Registration for an existing email returns the same public acknowledgement. | No new `account_registered`; M01 and F1 do not increase. |
| One person creates several drafts, activates the second, then reactivates it later. | One F1 completion; M03 counts distinct drafts; M08 counts each distinct activation and distinguishes reactivation. |
| Owner supplies recipients at draft creation and then saves repeatedly. | M04 qualifies once; no mandatory extra configuration step is invented. |
| Activation fails validation, corrected input succeeds, and transport retries replay success. | Two logical submissions: one rejection and one success. M07 is 50%; one committed activation. Unknown outcomes are not counted as rejection. |
| Two workers repeat release and recover after commit. | One M12 release and one F2 entrant per eligible grant, preserving the original release timestamp. |
| Recipient registers after release and arrives through a direct link. | Existing grant enters at release; verified later access can complete F2 without an email-click event. |
| Recipient viewed a locked capsule before release or its API request returns 403. | No qualifying post-release opening/display based on that visit and no content conversion. |
| Content API returns 200, but rendering fails or the tab never displays the content. | `recipient_content_served` alone does not increase M15; F2 stops before display. |
| Multiple tabs or later visits display the same capsule to the same grant. | One M14 and one M15 conversion; deduplicate event delivery and distinct-grant counting separately. |
| Another account submits a UI event with a copied grant ID. | Trusted enrichment/authorization rejects attribution; no valid recipient conversion. |
| One account-wide check-in clears three warning IDs. | Three M10 cycle completions and one distinct responding owner; login alone yields none. |
| An approval request is invalidated and the capsule reactivates. | Old request remains an invalidated non-completion if not already completed; old approval cannot satisfy the new activation's request. |
| Approval completed before invalidation, but the approver is later suspended. | Historical M09 completion remains; current release eligibility is evaluated separately. |
| ANY releases a capsule during an inactivity warning, before check-in. | Release counts; a later check-in cannot count as clearing that released capsule's warning. |
| Four email attempts lead to one SMTP acceptance; a failed notice is retried by an administrator. | M13 counts logical notifications, not attempts/cycles; pending work and the report's as-of time remain visible. No inbox-delivery claim. |
| A grant is removed after release before displaying text; another recipient succeeds. | Both stay in the original cohort, one completes and one has ACCESS_REMOVED as a known non-completion reason. |
| Owner is also a recipient, or an administrator participates independently. | Apply the permission path and contextual role; owner-only reads and administrator-only work do not inflate recipient value. |
| Events arrive late, UI collection is blocked, or historical detail expired. | Preserve known source times; mark incomplete coverage/unavailable history. Never convert a missing event into proof of failure or a zero historical count. |
| Account/capsule deletion occurs and an old backup is restored. | Purge linked analytical detail within the deletion bound; reconcile removed identities/access before new collection, and do not resurrect deleted event copies or extend backup expiry. |

### 6.3 Documentation acceptance

- Exactly 15 primary metric IDs; every row has a product question, formula/unit, time basis, dimensions, source, and resolving functional-requirement links.
- Both funnels reuse the catalogue, define stable units and clocks, and distinguish cumulative conversion from step conversion and incomplete observation.
- Every referenced analytical event has a definition, source, minimum attributes, and deduplication rule. Sources do not claim capabilities beyond the planned application and existing domain model.
- Worked counts, boundary times, retry handling, multi-role behavior, and privacy rules are internally consistent. All local documentation links and SRS heading anchors resolve; whitespace validation passes.
- No application code, public API fields/endpoints, SDKs, dashboards, or PDF exports are added. Runtime collection, cloud behavior, and UI-rendering evidence remain unverified until implementation.
