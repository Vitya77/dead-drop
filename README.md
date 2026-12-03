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
* [Security model: 3 flow DFDs, 20 threats, and mitigation plan](docs/security-model.md)
* [Resiliency model: CID and 24 failure scenarios](docs/resiliency.md), [CID image](docs/assets/resiliency-cid.png), and [RMA workbook](outputs/dead-drop-resiliency-20261203/dead-drop-rma.xlsx)

## Team

Developed as a team project for the **Object-Oriented Analysis and Software Design** course.
