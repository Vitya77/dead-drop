# Frontend verification

Date: 2026-12-15. Local synthetic data only; no public deployment or real inbox delivery is claimed.

## Environment and code checks

- macOS 26.6.2; Node 24.12.0; pnpm 9.15.0; Next.js 16.5.1 / React 19.2.8.
- Django, PostgreSQL, Redis, Celery worker/Beat, and Mailpit run in this repository's Docker Compose stack. Browser integration runs against the built production frontend through its same-origin rewrite.
- Production build: passed with Webpack. Turbopack's CSS compilation worker could not bind an internal port in this execution environment, including after escalation; the project scripts use the supported Webpack path.
- Frontend lint: passed. TypeScript: passed as part of the production build.
- Frontend focused tests: 18 passed, covering Unicode boundaries, participant normalization, DST ambiguity/gaps, policy summaries, safe return URLs, empty `202 Accepted` responses, refresh serialization, request headers, revocation, command keys, conflicts, and throttling feedback.
- Backend PostgreSQL suite: 127 passed, including recipient deep-link authorization and visibility, approval policy privacy/current-activation rules, and no-store response assertions.
- Docker Compose configuration: validated with `docker compose config --quiet`. The frontend Docker image itself was not built in this run; integration used the production Node server with the Compose backend.

## Browser integration

All 21 final browser scenarios passed against the production frontend. Results below combine the focused final runs; failed earlier runs were investigated and corrected before these results were recorded.

| Browser or engine | Exact version | Passed | Coverage |
| --- | --- | --- | --- |
| Playwright Chromium | 143.0.7499.4 | 5/5 | Authentication lifecycle, responsive layouts, participant/admin journey, failure/session cases, keyboard journey |
| Playwright Firefox | 144.0.2 | 5/5 | Same five scenarios |
| Playwright WebKit | 26.0 | 5/5 | Same five scenarios; this is engine coverage, not branded Safari |
| Installed Google Chrome | 159.0.8154.59 | 3/3 | Responsive layouts, participant/admin journey, failure/session cases; separate registration/recovery scenario not repeated |
| Installed Microsoft Edge | 159.0.4402.55 | 3/3 | Same three scenarios |

The repeatable suite exercises registration, unverified-account blocking, verification/recovery links from Mailpit, password reset, password-confirmed deletion, guided saving/activation, active edit/pause/reactivation, locked access, approval and release, inert script text, access removal, check-in, administrator restrictions, suspension/restoration, and failed-email metadata. Failure scenarios include lost save responses, stale ETags, concurrent session restore, cross-tab sign-out, and unsaved-navigation warnings.

Landing, authentication, editor, and reader layouts were checked for page-level horizontal overflow at 360, 768, and 1440 CSS pixels. Keyboard journeys used focus, Tab, Space, and Enter to sign in, author/save/activate, approve in another account, read, check in, and delete the synthetic capsule. Authentication forms also received tab-focus checks.

Screenshots are written under ignored `frontend/test-results/`; separate failure/output directories and the HTML report are also ignored. Passing these checks does not establish full accessibility certification.

The integration checks found and fixed empty `202 Accepted` handling, an email-verification/session-restore race, account-deletion redirect ordering, Chromium unsaved-history handling, and tablet decorative overflow. Repeated create/activate commands retain their idempotency keys. Test reloads wait for session restoration instead of intentionally cancelling a rotating refresh response and then reusing its old cookie.

## Limits and deployment follow-up

- Playwright Chromium, Firefox, and WebKit builds are engine-level test coverage. WebKit is not the branded Safari application or a physical iOS browser.
- The complete current and immediately previous major-release matrix from REQ-PORT-001 remains open. Installed branded Chrome/Edge versions are recorded above; their global release currency was not independently established. Previous-major browsers, branded Safari/Firefox testing, and physical mobile devices were not covered in this run.
- Vercel/HTTPS proxy behavior, deployed cookie flags and origin configuration, real email deliverability, infrastructure security, and production behavior remain unverified. The frontend guide documents the deployment checks.
- The local seed creates public synthetic credentials and one local administrator. It refuses a non-local frontend origin and must not be used in a public environment.
