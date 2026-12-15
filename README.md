# Dead Drop

Dead Drop is a digital time-capsule platform for storing messages and files that become available only when predefined conditions are met.

Possible unlock conditions may include:

* a specific date and time;
* approval from trusted people;
* a period of owner inactivity;
* a combination of multiple conditions.

The main idea is to allow users to securely prepare information for future delivery without giving recipients immediate access to it.

## Documentation

The course MVP supports plain-text messages; file attachments remain part of the broader product vision.

* [Software Requirements Specification (Markdown)](docs/srs.md)
* [Software Requirements Specification (PDF)](output/pdf/dead-drop-srs.pdf)
* [Documentation export and validation](docs/EXPORT.md)
* [Architecture and key flows](docs/architecture.md)
* [Deployment Model](docs/deployment.md): Vercel, Supabase and OCI free-tier public demo; [infrastructure diagram](docs/assets/deployment.svg) and [editable Graphviz source](docs/diagrams/deployment.dot).
* [Data model, ER diagrams, and retention policy](docs/data-model.md)
* [Analytics Model: 15 functional metrics, event dictionary, and two conversion funnels](docs/analytics-model.md)
* [Monitoring & Alerting Model: 15 operational metrics, 10 alert rules, and 5 mitigation runbooks](docs/monitoring-alerting-model.md)
* [Error handling design](docs/error-handling.md) and [OpenAPI specification](docs/api/openapi.yaml) ([Swagger UI](docs/api/index.html))
* [Concurrency and distributed patterns](docs/concurrency.md)
* [Operations: HTTPS profile, ops status, backup and restore](docs/operations.md)
* [Security model: 3 flow DFDs, 20 threats, and mitigation plan](docs/security-model.md)
* [Resiliency model: CID and 24 failure scenarios](docs/resiliency.md), [CID image](docs/assets/resiliency-cid.png), and [RMA workbook](outputs/dead-drop-resiliency-20261203/dead-drop-rma.xlsx)

## Running the backend

The Django REST API, Celery worker, Celery Beat, PostgreSQL, Redis and a local mail sink run through Docker Compose.

```bash
cp .env.example .env
docker compose up -d --build
curl localhost:8080/api/v1/health
```

* API: `http://localhost:8080/api/v1` ([OpenAPI contract](docs/api/openapi.yaml)).
* Mailpit (all outgoing email, including verification links): `http://localhost:8025`.
* Run the tests against the Compose PostgreSQL: `docker compose run --rm api pytest`.
* Configuration comes from the environment; every variable is listed in `.env.example`. Set `COOKIE_SECURE=1` behind HTTPS.

The backend lives in `backend/` as one Django project with the modules `identity`, `capsules`, `notifications`, `audit` and `administration`, following [architecture.md](docs/architecture.md) and [data-model.md](docs/data-model.md).

## Running the frontend

The responsive Next.js application lives in [`frontend/`](frontend/README.md). The complete local stack runs with `docker compose up -d --build`; open `http://localhost:3000`. Backend and Mailpit remain on ports 8080 and 8025.

For frontend development with the backend in Docker, run `docker compose up -d --build api worker beat mailpit`, then use Node 24.12.0 and run `corepack pnpm install --frozen-lockfile` followed by `corepack pnpm dev` inside `frontend/`. Browser requests use the frontend's same-origin `/api/v1/*` rewrite.

See the [frontend guide](frontend/README.md) for screens, verification commands, synthetic test accounts, and Vercel configuration.

## Team

Developed as a team project for the **Object-Oriented Analysis and Software Design** course.
