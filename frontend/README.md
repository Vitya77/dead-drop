# Dead Drop frontend

English responsive Next.js 16 App Router application with React 19, TypeScript, Tailwind CSS, selected shadcn/ui primitives, and TanStack Query v5. Matches the text-only [SRS](../docs/srs.md).

## Local development

From the repository root:

```sh
cp .env.example .env
docker compose up -d --build api worker beat mailpit
cd frontend
nvm use
corepack pnpm install --frozen-lockfile
corepack pnpm dev
```

Open [the app](http://localhost:3000) and [Mailpit](http://localhost:8025). The API remains available on port 8080. The default server-only `API_UPSTREAM` is `http://localhost:8080`; override in `.env.local` using `.env.example` if necessary. No public API URL or backend credentials are needed in the browser.

Alternatively, `docker compose up -d --build` starts the frontend on port 3000 too. The Compose frontend uses `http://api:8000` as its upstream. Rebuild that service after source changes; for hot reload use the host development command above.

Node is pinned to 24.12.0 and pnpm to 9.15.0. Scripts use Next.js's supported Webpack compiler because Turbopack's CSS worker could not bind its internal port in the implementation environment. No framework API depends on this compiler choice.

## Screens and behavior

- `/`: public introduction; `/register`, `/login`, `/verify-email`, `/forgot-password`, `/reset-password`: identity flows.
- `/capsules`: signed-in home, with state filters and cursor pagination. `/capsules/new` and `/capsules/:id/edit`: four-step editor. `/capsules/:id`: owner content, condition state, history, and delivery metadata.
- `/received` and `/received/:id`: invitations and released reader; removal does not withdraw an independent approval role.
- `/approvals`: current requests, policy summary, and irreversible confirmation. `/notifications`: notices and read status.
- `/check-in`: explicit account-wide check-in and active inactivity deadlines. `/account`: profile and password-confirmed deletion.
- `/admin`: administrator-only account controls and failed email retry metadata; it never exposes message content.

Drafts save only through explicit actions and never persist in browser storage. Active edits require confirmation before the first save pauses evaluation and invalidates approvals. ETag conflicts preserve entered text and require review of the server version. Create and activation retries reuse their command key when the submitted command is unchanged. A network failure is not success; an unconfirmed create must be resolved before submitting a different create payload.

Dates use the browser's named time zone; review shows the date's actual UTC offset. Temporal rejects nonexistent and ambiguous local times. The API receives an absolute UTC instant and enforces authoritative date bounds. Visible status views refetch every 30 seconds and on focus; editor initialization does not refetch on focus or replace unsaved text. Browser back, in-app links, and full-page navigation warn about unsaved changes.

## API and session boundary

The Next.js rewrite forwards `/api/v1/*` to Django without adding business logic. Access tokens live only in JavaScript memory. Session reload uses Django's HttpOnly refresh cookie and readable `csrf_token` cookie; refresh/logout send `X-CSRF-Token`. A Web Lock serializes login/refresh/logout across tabs, and each refresh reads the latest CSRF cookie after acquiring the lock. BroadcastChannel clears private state in other tabs after login/logout/session loss. The supported browser must provide Web Locks in a secure context (HTTPS or localhost).

Queries and responses are not persisted, and API responses carry `private, no-store` through the frontend. Problem Details display field messages, retry delay, and a support reference when available. Message content is rendered as escaped plain text. Verification/recovery tokens are consumed from the email URL into page memory and removed from the displayed URL; these pages use `Referrer-Policy: no-referrer`.

The focused backend additions are `GET /received/{capsuleId}` and `policy`/`approverCount` fields in `GET /approvals`; see the [OpenAPI contract](../docs/api/openapi.yaml). No database migration is required.

## Checks

```sh
corepack pnpm lint
corepack pnpm typecheck
corepack pnpm test
corepack pnpm build
```

Backend verification, from the repository root:

```sh
docker compose run --rm api pytest
```

For real browser integration checks, seed synthetic local-only accounts from the repository root:

```sh
docker compose exec -T api python manage.py shell < frontend/e2e/seed.py
cd frontend
corepack pnpm exec playwright install chromium firefox webkit
corepack pnpm test:e2e
```

The frontend and backend must already be running. The seed refuses a non-local frontend origin. It registers `owner.frontend@example.test`, `recipient.frontend@example.test`, `approver.frontend@example.test`, and `admin.frontend@example.test`, with the synthetic password `thoughtful future demo 2026`. Only the last account receives local demo administrator privileges. Browser setup verifies the accounts using their real emails captured by Mailpit. Use only this disposable local database; these are public test credentials.

The browser suite creates synthetic capsules and exercises owner/recipient/approver/admin flows, locked and removed access, inert script text, session reload and concurrent tabs, failed saves, version conflicts, and responsive layouts. Screenshots, failure traces, and HTML reports stay in ignored `test-results/` and `playwright-report/`. The checked-in [verification record](../docs/frontend-verification.md) distinguishes engine coverage from the SRS's branded-browser and previous-major matrix.

`e2e/keyboard.spec.ts` completes the capsule journey with focus, Tab, Space, and Enter. To include installed branded Chrome/Edge with temporary test profiles, set `E2E_BRANDED=1` and select the `chrome`/`edge` Playwright projects. Repeated registration/verification runs remain subject to the real backend's rate limits; the test harness does not weaken them.

## Vercel deployment preparation

1. Import the existing Git repository and set the Vercel root directory to `frontend`; use Node 24 and the committed pnpm version/lockfile. Build: `pnpm build`. The checked-in Vercel configuration selects Frankfurt (`fra1`), matching the existing deployment model.
2. Set **server-only** `API_UPSTREAM` to the HTTPS backend origin, without an `/api/v1` suffix. Rewrites are captured at build time, so redeploy after changing it.
3. Configure Django `FRONTEND_BASE_URL` and `ALLOWED_ORIGINS` to the exact stable frontend HTTPS origin, `COOKIE_SECURE=1`, appropriate `DJANGO_ALLOWED_HOSTS`, and the deployment model's trusted-proxy settings. Do not set a cross-domain cookie Domain or expose database, SMTP, or ops credentials to Vercel client variables.
4. Verify login, refresh on reload and across tabs, logout, forwarded `Set-Cookie`, ETags/idempotency headers, no-store responses, verification/reset links, and cross-account denial through the deployed rewrite. Confirm that an unauthorized direct backend request remains denied.

For a self-hosted frontend image use Docker target `production` and pass the correct `API_UPSTREAM` build argument. The image runs as the unprivileged `node` user. Public deployment, real inbox deliverability, and production browser/proxy proof remain separate from local verification.
