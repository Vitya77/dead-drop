# Dead Drop: Deployment Model

**Baseline:** 2026-12-03. **Status:** planned infrastructure for a non-commercial course MVP using synthetic capsule data and real participant email addresses. No cloud resources, application code or deployment configuration have been provisioned by this document. The [SRS](srs.md), [architecture](architecture.md), [security model](security-model.md) and [resiliency model](resiliency.md) share this deployment baseline.

## 1. Infrastructure diagram

![Dead Drop public demo infrastructure](assets/deployment.png)

[SVG](assets/deployment.svg) is suitable for zooming and printing. [Graphviz source](diagrams/deployment.dot) is the editable source of truth. The diagram describes the planned public demo, including external monitoring; local development is specified in section 5. Resource IDs R1-R9 match the inventory below. Solid arrows carry application traffic; dashed arrows carry operations, deployment or telemetry. An arrow crossing a provider boundary traverses the public Internet with authenticated, encrypted transport. It does not imply a private network or replication.

| Symbol / boundary | Resource type | Meaning and responsibility |
| --- | --- | --- |
| Rounded service box | Managed service / PaaS | Provider runs the underlying machines; the team still controls application settings, credentials and data access. |
| Nested VCN, subnet and VM boundaries | Network and compute / IaaS | Oracle provides infrastructure; the team patches Ubuntu, Docker, containers and the host firewall. A VM is a shared failure and root-compromise boundary. |
| Component box inside the VM | Container / process | One deployable runtime role, not an independent server or availability zone. API, worker and Beat share one backend image. |
| Cylinder | PostgreSQL database | Persistent authoritative domain state. Supabase manages storage and database infrastructure. |
| Folder | Object storage bucket | Independent retained objects, not a mounted database disk or a live database replica. |
| Disk box | Persistent boot volume | OS, image layers, Caddy certificate state and bounded local diagnostics. It is not the only location of a backup or domain record. |

## 2. Resource inventory and placement

| ID | Resource / selected service | Configuration and purpose | Team responsibility |
| --- | --- | --- | --- |
| R1 | Vercel Hobby | Next.js UI, managed HTTPS/CDN, stable production `*.vercel.app` origin; external rewrite `/api/v1/:path*` to the same path on R3. Place regional frontend functions in Frankfurt (`fra1`). | Build settings, routing, cache policy and deployment access. No database credentials in Vercel or the browser. |
| R2 | DuckDNS | One free `*.duckdns.org` name resolving to R3's public IPv4 address. Use the allocated name as backend TLS identity; update DNS after address replacement. | Protect the DNS update token and verify resolution. The name is not a mail-sending domain. |
| R3 | OCI Always Free compute | One `VM.Standard.A1.Flex`, 2 OCPU, 12 GB RAM, Ubuntu ARM64, 50 GB encrypted boot volume. OCI home region Frankfurt (`eu-frankfurt-1`), one VCN, public subnet, Internet Gateway and ingress rules. | OS/Docker patches, SSH keys, limits, time synchronization and manual deployment. No paid load balancer, NAT Gateway, second VM or automatic failover. |
| R4 | Supabase Free PostgreSQL | One Frankfurt (`eu-central-1`) project. API, workers and backup process use the shared session pooler on TCP 5432 with verified TLS. Database is outside the OCI network. | Schema/migrations, least-privilege roles, connection budget, backup exports and account access. Disable the Supabase Data API and do not enable Auth, Realtime or application file storage. |
| R5 | Brevo SMTP Free | `smtp-relay.brevo.com:587`, require STARTTLS and certificate validation. Only workers send verification/recovery mail and generic capsule notices. | Account activation, verified sender mailbox, quotas, failed attempts and actual inbox checks. No capsule text in notices. |
| R6 | OCI Object Storage | Private Standard storage buckets in Frankfurt for encrypted daily exports and separately protected recovery evidence/checkpoints. Off-host relative to R3 and independent of a restored Supabase snapshot. | Encryption before upload, separate IAM permissions, retention, evidence coverage and restore drills. Same OCI account/region remains a correlated risk. |
| R7 | OCI Monitoring / Logging | Host metrics, bounded sanitized logs and custom background/backup signals; OCI alarms/Notifications report stalled progress and stale backups to the operator. | Agent configuration, signal publication, retention, alert delivery and checking for missing signals. These are planned controls, not observed monitoring. |
| R8 | GitHub repository / operator workstation | Vercel builds from `main`. Operator builds ARM64 backend images on R3 from a recorded commit/tag and deploys over restricted SSH. | Record frontend deployment, backend image/commit and schema version together; hold backup decryption keys outside R3. |
| R9 | Grafana Cloud Free Synthetic Monitoring | One independent public-probe scripted API check every 60 s through the Vercel origin; verifies ordinary authenticated read and background progress. Native metrics/logs have 14-day retention; daily availability aggregates are archived privately in R6. | Synthetic user and separately scoped ops credential, managed secrets, assertions, missing-sample alarms, email delivery, usage budget and daily report coverage. Planned, not provisioned; see the [Monitoring & Alerting Model](monitoring-alerting-model.md). |

Frankfurt is the selected design location, not a claim that an account or free instance is available. Before provisioning, confirm home-region selection, A1 capacity, account verification and current quotas. If unavailable, stop and revise the placement explicitly; do not silently switch to paid resources or a temporary trial.

### Backend runtime allocation

| Container / process | Initial allocation | State and exposure |
| --- | --- | --- |
| `proxy` | One Caddy container | Public TLS termination; persistent certificate directory; forwards only intended API paths to `api`. |
| `api` | One Django/Gunicorn container | Private Docker port; identity, current authorization and domain transactions. |
| `worker` | One Celery worker container, initially two execution slots | Evaluation, outbox delivery and cleanup; rechecks database state. Scale only after connection/load measurements. |
| `beat` | Exactly one Celery Beat container | Emits evaluation and recovery requests every 30 seconds. Stop the old Beat before starting the new one. |
| `redis` | One authenticated Redis container | Private Docker port 6379. Carries task identifiers and rate-limit state, never the sole release schedule. Broker loss recovers from PostgreSQL; auth throttling fails closed. |
| Backup / telemetry jobs | Host systemd timers and monitoring agent | Independent of Beat/Redis. Export, encrypt and upload backups; publish health metadata without capsule text. |

Container restarts can recover a crashed process; they do not recover a failed VM, a paused database or a provider outage. Set Docker memory/log limits, graceful termination and process health checks during implementation. The ARM64 VM requires ARM64-compatible images and dependencies.

## 3. Connectivity and security

| Path | Protocol / port | Exposure and control |
| --- | --- | --- |
| Browser -> Vercel | HTTPS 443 | Stable application origin for UI and `/api/v1/*`. Never cache authenticated content in the shared CDN. |
| Vercel -> DuckDNS name -> Caddy | HTTPS 443 | Public cross-provider backend ingress with valid upstream certificate; DuckDNS is DNS resolution, not a traffic proxy. |
| Internet -> Caddy | HTTP 80 | ACME HTTP challenge and HTTPS redirects only. Credential submissions are not processed over plaintext. |
| Operator -> VM | SSH 22 | Source-IP allowlist, key authentication, no password/root login. Do not mount the Docker socket into application containers. |
| Caddy -> Django | HTTP 8000 | Only inside the private Docker network; not published on the VM interface. |
| API / Beat / worker -> Redis | Redis TCP 6379 | Docker network only, role-appropriate credentials. No public broker port. |
| API / worker / backup -> Supabase session pooler | PostgreSQL TLS 5432 | Verify hostname/CA, use session mode for the persistent backend and logical dumps. Bound initial API and worker connection demand; do not use the privileged migration role at runtime. |
| Worker -> Brevo | SMTP STARTTLS 587 | Fail if TLS/certificate validation fails; no plaintext fallback. |
| Jobs / recovery publisher -> OCI services | HTTPS 443 | Scoped identity/IAM; ordinary runtime cannot delete recovery history or obtain backup decryption keys. |
| Grafana public probe -> Vercel -> backend | HTTPS 443 | Dedicated synthetic login/read plus proposed machine-authenticated read-only health interface through the fixed origin. No message-content access or authorization bypass; the ops wire contract must be defined before implementation. |
| Availability archive timer -> Grafana / OCI Object Storage | HTTPS 443 | Scoped telemetry-read and operational-report-write credentials; daily aggregate metadata only, separate from backup/recovery evidence. |
| VM -> resolver / time source | DNS 53 / NTP 123 | Host/platform DNS and synchronized UTC. Clock drift is an operational fault, never client-supplied release authority. |

The browser sends requests to the Vercel application origin. External rewrites are transport routing, not a second business backend. Keep access tokens in memory and refresh cookies host-only, Secure, HttpOnly and SameSite=Strict. Do not set a cookie Domain for the DuckDNS hostname. Forward cookie/CSRF headers and `Set-Cookie` correctly; test rotation, logout and reload through the deployed rewrite.

Django must enforce a fixed approved frontend origin for login and cookie-authenticated mutations. Use a configured public link origin for verification/reset links. Validate allowed hosts, sanitize forwarded headers at the trusted proxy boundary and never derive trust or credential-link destinations from arbitrary `Host` or `X-Forwarded-*` headers. Direct access to the publicly reachable backend does not bypass identity, CSRF, rate limits or object authorization. Private responses carry `Cache-Control: private, no-store`; do not enable external rewrite caching for API paths.

Supabase is PostgreSQL hosting only. Disable its Data API, use an application-owned schema and revoke unnecessary `PUBLIC`/anonymous privileges. Domain access is enforced by Django for every request/task. Supabase connection pooling is not authorization. Its managed encryption at rest does not provide E2EE or hide plaintext from privileged database operators.

Store backend secrets in root/operator-readable files outside Git and images, mounted as Docker secrets or supplied as protected environment variables. Separate runtime DML, migration DDL, backup read/export, recovery publication, restore read and retention-delete permissions. Keep the backup private decryption key on the protected operator workstation; the backup job receives only the encryption recipient/public key. Keep a separately controlled recovery checkpoint so a snapshot and its own checkpoint cannot certify each other.

## 4. Free-tier budget and limitations

Provider facts below were checked on 2026-12-03. Recheck linked documentation before deployment; quotas and account eligibility can change. Estimated subscription cost is $0 only within these limits, excluding the operator's computer/connectivity. There is no dependency on 30-day credits or a purchased domain.

| Service | Published free boundary / condition | Demo operating budget and consequence |
| --- | --- | --- |
| Vercel Hobby | Personal, non-commercial use; fair-use transfer allowance up to 100 GB. | Course demo only. Use the personal GitHub repository and designated maintainer account; do not assume paid team collaboration or an SLA. Quota exhaustion can interrupt UI and proxied API access. |
| OCI Always Free | A1 allowance 1,500 OCPU-hours / 9,000 GB-hours monthly, equivalent to 2 OCPU / 12 GB; 200 GB combined boot/block volumes; 20 GB object storage for an Always Free-only account. | One VM with 50 GB boot storage; budget at most 5 GB object storage for this demo. Verify other tenancy usage. Card verification is accepted; do not upgrade or allocate paid resources implicitly. Idle instances may be reclaimed and capacity is not guaranteed. |
| Supabase Free | 500 MB database, 5 GB uncached egress, two active projects; low-activity projects may pause. Managed downloadable daily backups are a paid-plan facility. | Initial synthetic database and each export target at most 50 MB. Reserve at most 2 GB/month for backup transfer and keep total uncached egress below 4 GB/month, leaving headroom. Monitor actual usage; 30 full 500 MB exports would exceed the free egress budget. |
| Brevo Free | 300 email sends/day; sender verification and transactional account activation required. | Budget at most 100 recipient sends/day including retries and credential mail. Without an owned authenticated domain, Brevo temporarily substitutes a provider-controlled sender address. This is an explicit demo limitation, not a durable custom-domain mail setup. |
| DuckDNS / Caddy | Free DNS name; automated public ACME certificates. | Protect the token and Caddy state; DNS/TLS can independently fail. The allocated hostname and Vercel URL are recorded during provisioning, never presented here as already registered. |
| Monitoring / logging | OCI Always Free ingestion, retrieval, logging and notification quotas apply. | Budget 50 MB/day sanitized diagnostic logs with 30-day expiry; keep metadata-only security audit for the existing 90-day policy in restricted off-host storage. Monitor actual tenancy usage and retention. No separate monitoring VM. |
| External availability checks | Grafana Cloud Free includes 100,000 API test executions/month; generated telemetry also consumes its own allowances. | One probe/check with a run deadline below 60 s: at most 44,640 executions in 31 days. Recheck availability of scripted checks/secrets and all usage limits; no paid plan or extra probes implicitly. Archive daily aggregates before the 14-day native history expires. OCI APM's 10 free runs/hour do not satisfy one-minute sampling. |

These budgets are operating assumptions, not new user-facing product limits or measured capacity. Check database size, export size, egress, email usage, disk and logging consumption before each demo. Alert at 80% of a published quota; the team must reduce synthetic data/traffic or explicitly revise the model before exceeding it. Never disable validation, retention or backups to appear within budget. Real periodic evaluation may generate database activity, but it is not a promise that Supabase will never pause; do not add artificial keep-alive traffic.

## 5. Environments and release procedure

| Environment | Topology | Identity, data and email |
| --- | --- | --- |
| Local development | One Compose host: proxy, Next.js, Django, worker, one Beat, PostgreSQL, Redis, Mailpit. | Local credentials and synthetic data only; Mailpit UI stays local. A local mailbox capture is not external deliverability evidence. |
| Public course demo | R1-R8, one backend VM, one Supabase project. | Separate secrets and synthetic capsule content; actual participant mailboxes receive consented test mail. Use Brevo. No independent staging environment. |

Vercel preview deployments do not receive demo credentials or access to its live API/database; use isolated mock responses until an isolated preview environment is explicitly designed. The stable production URL alone is the allowed demo origin. The local topology is the development convenience, not the public deployment diagram.

### Initial provisioning prerequisites

- Confirm free accounts, quotas and ARM capacity; protect provider/operator accounts with MFA. Record allocated addresses and the fixed public application origin.
- Create VCN/subnet/gateway, source-restricted SSH and Caddy ingress; install/patch Ubuntu, Docker and time synchronization. Confirm no other container port is published.
- Create Supabase project, schema/roles, TLS trust and disabled Data API. Create separate backup/evidence buckets, encryption recipient, checkpoint ownership and retention permissions. Configure metrics/log expiry and the operator alert destination.
- Configure R9's independent probe, synthetic fixture/login, scoped ops health access and daily aggregate archive under the [monitoring model](monitoring-alerting-model.md). Verify missing-data and email delivery behavior without relying on Brevo. D-01 remains open until its acceptance evidence exists.
- Activate Brevo transactional sending and verify a controlled sender mailbox. Test actual delivery to the demo recipients before relying on verification/reset mail.
- Configure Vercel routing, backend secrets and Caddy HTTPS; run the acceptance scenarios below before enabling public access or Beat.

### Version release and rollback

1. Record the target Git commit/tag, frontend deployment identifier, backend image tag and expected schema migration. Build the backend image on the ARM64 VM and retain the previous known-good image. Review API compatibility before merging `main`, because Vercel deploys automatically.
2. Create and verify a fresh encrypted backup and independent recovery coverage. Put API mutations and evaluation into maintenance, drain in-flight worker transactions, and stop Beat and workers. Do not acknowledge writes during maintenance.
3. Apply reviewed migrations once using the migration role. Start the target API and worker image, then exactly one Beat. Preserve proxy certificate state and persistent operational data.
4. Check TLS, login/refresh, an authorized read and committed command, background progress, notification transport and recovery publication. Reopen access only after checks pass. Record the frontend/backend/schema combination and downtime.
5. If the schema remains backward-compatible, restore the previous backend image and matching frontend deployment and repeat checks. A frontend promotion/rollback is deliberate; do not assume rolling back `main` coordinates both providers.
6. For an incompatible migration, keep maintenance enabled and use a reviewed forward fix or protected database restore. Restore is a recovery event with possible RPO loss: reconcile deletion/access-removal/known-release evidence before access or evaluation resumes. Never blindly run reverse migrations or treat an old image as a database rollback.

This is an operational runbook for future implementation, not an executable deployment script. No GitHub Actions pipeline, Terraform or cloud mutation is added by this design.

## 6. Backup, recovery and observability

Run host-timer exports every 23 hours independently of Celery, allowing one hour for completion/retry before the previous recovery point reaches 24 hours. Produce a consistent logical dump with the read/export role, encrypt before upload, record snapshot start/completion, checksum and expiry, and validate successful upload. Measure recovery-point age from the snapshot's data time, not upload completion. Bound overlapping jobs and report an RPO breach if no usable point remains within 24 hours; a later completion does not erase it. Do not keep plaintext exports in Git, logs or persistent temporary files. The operator keeps restore keys separately from storage-read credentials.

Snapshots expire 30 elapsed days after creation, including drill copies. Configure cleanup to remove expired objects and versions; verify the expiry boundary rather than assuming a daily lifecycle sweep is an exact-time guarantee. Keep snapshots private and gate restore authorization by expiry. Recovery evidence uses separate storage/permissions: removal records survive at least the existing 60-day remanence window, release evidence survives as long as relevant capsule/backup state requires, and checkpoints are independently controlled. Retention must cover noncurrent versions; versioning is not permission to retain expired content.

A lost backend VM leaves Supabase data intact: rebuild the VM, restore secrets/Caddy settings under operator control, reconnect to the database and recover pending work. A destructive database loss requires an unexpired verified backup, a compatible schema and protected recovery evidence. Keep public access and evaluation disabled, restore, establish independent coverage, apply removals and known releases idempotently, and only then reopen. If evidence or keys are missing, keep affected data inaccessible. A provider/account-wide failure can also remove OCI recovery storage; no cross-region or cross-account disaster recovery is claimed.

The [Monitoring & Alerting Model](monitoring-alerting-model.md) owns 15 operational metrics, 10 alert families and 5 runbooks. Collect API latency/errors, worker/Beat process state, last completed evaluation/recovery scan, oldest pending work, failed email count, backup age, VM resource pressure, connection budgets, clock synchronization and quotas. Planned OCI alarms flag progress older than 60 seconds, backup age over 24 hours and missing emitted signals. R9 independently checks authenticated access and background progress through R1 every minute. OCI Notifications/Grafana email reach the operator independently of Brevo; monitoring is continuous but the maintainer does not provide 24/7 human response. Sanitize all logs and restrict audit export; diagnostic retention is 30 days and audit retention is 90 days. Credential email secrets are needed by delivery but never belong in operational logs.

**Open demo gap D-01:** independent once-per-minute authenticated sampling now has a planned R9 implementation path, replacing indefinite deferral. It remains unimplemented/unverified. Close D-01 only after the probe, missing-data alerts, privacy checks, daily availability archive and full calendar-month measurement have evidence. Grafana's 14-day history alone cannot establish monthly availability; private R6 aggregates retain scheduled/available/missing counts for at most 12 calendar months after the report month. These content-free operational reports have a separate prefix/policy from 30-day snapshots and protected recovery evidence. In-host checks and provider metrics cannot establish end-to-end availability during host loss, DNS/TLS failure or Vercel failure. No bounded detection time or measured monthly availability is claimed. The SRS 99% target and missing-sample rules remain unchanged. Likewise, the 60-second release target and 24-hour RPO/RTO need application/load/restore evidence. The 2-OCPU ARM demo and remote free database are not the SRS's original 4-vCPU / 8-GB reference fixture.

## 7. Acceptance and evidence

| Check | Required future result | Traceability |
| --- | --- | --- |
| Browser and proxy trust | Login, reload/refresh rotation, logout and replay rejection work through Vercel; wrong origins/CSRF/poisoned proxy headers fail; HTTP credentials are never processed. | SC-02, SC-20; REQ-SEC-001/003 |
| Confidential traffic | Two accounts cannot share cached content; direct backend requests still enforce authorization; browser and frontend bundles contain no DB, SMTP or infrastructure secrets. | SC-12, SC-16, SC-20 |
| Port and privilege inspection | Only Caddy 80/443 and restricted SSH are public; broker/API ports stay private; runtime cannot migrate schema, delete evidence or decrypt exported backups. | SC-20; security V16/V17/V20 |
| Remote database | Verified TLS/session-pooler connection and migration/export work; wrong credentials, certificate failure, quota exhaustion and project pause fail closed. Measure connection and egress demand. | SC-17, SC-20 |
| Background recovery | Stop worker, Beat and Redis separately; pending work survives and catches up without duplicate release, with full inactivity grace and exactly one Beat after redeploy. | SC-10, SC-11, SC-17 |
| Real mail | Verification and recovery reach controlled participant inboxes; credential links use the fixed frontend origin; quota/rejection/timeout preserve bounded attempts and independent release state. | SC-01, SC-03, SC-13 |
| Restore and retention | Restore an encrypted snapshot to an isolated target, reconcile deleted rights/known releases, reject expired copies and missing coverage, measure recovery-point age and total restore time. | SC-15, SC-17; REQ-REL-001/COMP-001 |
| Release and rollback | Recorded commit/image/schema combination can be deployed and rolled back safely under a compatible schema; incompatible schema recovery remains gated. | SC-20; REQ-MAINT-001 |
| Monitoring | Exercise stale progress/backup, missing signals, external probe failure, daily archive failure and private ops authorization. Apply the monitoring model's acceptance cases. D-01 stays open until independent authenticated sampling, archive/privacy/delivery checks and a full calendar-month observation have evidence. | SC-16, SC-18; REQ-OBS-001/AVAIL-001 |

All runtime checks remain **Planned / Not collected**. Diagram rendering, workbook recalculation, link validation and PDF inspection are documentation evidence only. No API wire contract, entity schema, release policy or permission rule changes with this deployment model.

## 8. Sources and artifact maintenance

Provider sources checked on 2026-12-03:

- [Oracle Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) and [account/card/SLA FAQ](https://www.oracle.com/cloud/free/faq/).
- [Vercel Hobby](https://vercel.com/docs/plans/hobby), [fair use](https://vercel.com/docs/limits/fair-use-guidelines) and [external rewrites](https://vercel.com/docs/routing/rewrites).
- [Supabase pricing](https://supabase.com/pricing), [pausing](https://supabase.com/docs/guides/platform/free-project-pausing), [database connections](https://supabase.com/docs/guides/database/connecting-to-postgres), [backups](https://supabase.com/docs/guides/platform/backups), [Data API controls](https://supabase.com/docs/guides/api/securing-your-api) and [verified TLS](https://supabase.com/docs/guides/platform/ssl-enforcement).
- [Brevo plan limits](https://help.brevo.com/hc/en-us/articles/208589409-About-Brevo-s-pricing-plans), [SMTP setup](https://help.brevo.com/hc/en-us/articles/7924908994450-Send-transactional-emails-using-Brevo-SMTP), [sender verification](https://help.brevo.com/hc/en-us/articles/208836149-Create-a-new-sender-From-name-and-From-email) and [temporary sender replacement](https://help.brevo.com/hc/en-us/articles/14925263522578-Comply-with-Gmail-Yahoo-and-Microsoft-s-requirements-for-email-senders).
- [DuckDNS](https://www.duckdns.org/faqs.jsp) and [Caddy automatic HTTPS](https://caddyserver.com/docs/automatic-https).
- [Grafana Synthetic Monitoring](https://grafana.com/products/cloud/synthetic-monitoring/), [execution accounting](https://grafana.com/docs/grafana-cloud/platform/pricing-and-usage/synthetic-monitoring/) and [Free-plan retention](https://grafana.com/pricing/); monitoring-specific sources and operational budgets are in the [Monitoring & Alerting Model](monitoring-alerting-model.md#7-provider-sources-and-implementation-boundary).

Rebuild both diagram formats after editing the source:

```sh
rtk proxy dot -Tsvg docs/diagrams/deployment.dot -o docs/assets/deployment.svg
rtk proxy dot -Tpng -Gdpi=150 docs/diagrams/deployment.dot -o docs/assets/deployment.png
```

Inspect the rendered diagram for clipped labels and ambiguous arrows. Keep component/security/resiliency views consistent with this inventory and distinguish the local single-host development environment from the public demo. See [EXPORT](EXPORT.md) for regenerating and reviewing the existing SRS PDF.
