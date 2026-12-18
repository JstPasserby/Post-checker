# post-checker

post-checker moderates posts that pair an image with a caption. It records which model bundle scored a post, which policy produced the decision, and how a moderator corrected it. Those corrections feed a drift check that can register a new candidate for admin review. The scoring and training steps are deterministic stubs.

## Quickstart

Install Docker with BuildKit, Compose v2 and curl. The image build uses uv in a temporary build stage to install the packages from `requirements.txt`. Keep local ports 5432, 8000 and 8001 free. From the repository root, run the following once for a fresh checkout.

```sh
cp .env.example .env && docker compose up --build
```

In another terminal, check that PostgreSQL and both APIs are healthy.

```sh
docker compose ps
curl -fsS http://127.0.0.1:8000/v1/health
curl -fsS http://127.0.0.1:8001/v1/health
```

Both health endpoints return `{"status":"ok"}`. Compose probes `/v1/ready` on each API. The example keys are for local development only. Try an authenticated registry read with the example user key.

```sh
curl -fsS -H 'Authorization: Bearer demo-user' http://127.0.0.1:8001/v1/model-info
```

A fresh database has no champion. The ML service reports `degraded: true` and uses the fallback bundle for assessments. Stop the stack with `docker compose down`. The named PostgreSQL volume retains cases, feedback and registry data. Uploaded files live in the moderation container and disappear when it is removed.

## Architecture

![Component diagram showing the moderation API, ML service and worker with their PostgreSQL schemas](docs/images/components.png)

Moderation owns cases, decisions and the feedback outbox. ML Lifecycle owns feedback ingestion, drift reports, training runs and the model registry. They share a PostgreSQL instance and exchange data over HTTP. See the [architecture and Mermaid source](docs/architecture.md), [database layout](docs/db.md), [request sequences](docs/sequences.md) and [ADR index](docs/adr/README.md).

After recording feedback, run the publisher and drift check once each. The publisher uses the service key in `.env`. The optional worker exits after printing its summary.

```sh
docker compose exec moderation-api python -m moderation.infrastructure.export.job
docker compose run --rm ml-worker
```

## API surface

Use `Authorization: Bearer <token>` for protected operations. The ML registry accepts `user`, `moderator`, `service` and `admin` for reads. Send a UUID in `Idempotency-Key` when creating posts or feedback. See [API conventions](docs/api-conventions.md) for payloads, pagination, roles and retry behavior.

| Service | Method | Path | Role | Success |
| --- | --- | --- | --- | --- |
| Moderation · 8000 | GET | `/v1/health` | Public | 200 |
| Moderation · 8000 | GET | `/v1/ready` | Public | 200 |
| Moderation · 8000 | POST | `/v1/uploads` | user | 201 |
| Moderation · 8000 | POST | `/v1/posts` | user | 201 |
| Moderation · 8000 | GET | `/v1/cases` | user or moderator | 200 |
| Moderation · 8000 | GET | `/v1/cases/{case_id}` | user or moderator | 200 |
| Moderation · 8000 | POST | `/v1/feedback` | moderator | 201 |
| ML · 8001 | GET | `/v1/health` | Public | 200 |
| ML · 8001 | GET | `/v1/ready` | Public | 200 |
| ML · 8001 | POST | `/v1/assess` | Internal, no token | 200 |
| ML · 8001 | POST | `/v1/ingest/feedback` | service | 202 |
| ML · 8001 | GET | `/v1/models` | Any authenticated role | 200 |
| ML · 8001 | GET | `/v1/model-info` | Any authenticated role | 200 |
| ML · 8001 | POST | `/v1/models/{version}/promote` | admin | 200 |
| ML · 8001 | POST | `/v1/models/{version}/retire` | admin | 200 |

## Local development

Use Python 3.12 with pip, venv and Make. The Makefile creates and runs tools from `.venv` at the repository root.

```sh
make install
make test
make lint
make format
make export-schemas
make export-openapi
```

Tests use SQLite and in-process HTTP clients by default. Set `DATABASE_URL` to a dedicated PostgreSQL test database to exercise both services' startup and reads against PostgreSQL.

To run the jobs directly on the host against the quickstart stack, use localhost instead of the Compose service names. The following values match [the example environment](.env.example).

```sh
export DATABASE_URL=postgresql+psycopg://post_checker:local-dev@127.0.0.1:5432/post_checker
export MODERATION_INGEST_URL=http://127.0.0.1:8001/v1/ingest/feedback
export SERVICE_API_KEY=demo-service
make export-feedback
make drift-check
```

## Contracts and CI

`make export-schemas` runs [the schema exporter](scripts/export_schemas.py) to generate two published JSON Schemas from Pydantic models.

- [assess.v1.schema.json](contracts/assess.v1.schema.json) describes ML assessment responses validated by moderation.
- [feedback_export.v1.schema.json](contracts/feedback_export.v1.schema.json) describes feedback batches validated by ML Lifecycle.

`make export-openapi` reads both FastAPI apps offline and writes `dist/openapi.moderation.json` and `dist/openapi.ml.json`. Each operation includes bearer security metadata and an `x-roles` list. The generated OpenAPI files are ignored by Git.

On pushes and pull requests, [CI](.github/workflows/ci.yml) runs Ruff and pytest with Python 3.12 and PostgreSQL 16. It regenerates both published schemas and runs `git diff --exit-code contracts/` to detect drift, then verifies OpenAPI export. Compose builds and startup are tested locally. CI has no deployment step.

## What is stubbed

- **Inference.** The ML service hashes the image digest, caption and category to produce repeatable scores. It does not inspect image pixels or understand the caption. No text, image or fusion models have been trained. [ADR-0008](docs/adr/0008-late-fusion-for-mvp.md) and [ADR-0009](docs/adr/0009-finetune-pretrained-models.md) describe how trained models could replace the stub behind the same contract.
- **Identity.** Environment-configured bearer keys grant roles. There are no user accounts or token expiry. See [ADR-0011](docs/adr/0011-api-keys-identity-out-of-scope.md).
- **Retraining.** Drift uses actual ingested corrections. The trainer derives metrics from a run UUID and records a placeholder artifact path. Promotion changes the bundle tag returned by assessment while scores remain deterministic. See [ADR-0017](docs/adr/0017-model-promotion-rules.md).
- **Assessment timing.** Moderation waits up to ten seconds for synchronous assessment. HTTP 202 with polling for assessment is out of scope. See [ADR-0010](docs/adr/0010-sync-assessment-with-timeout.md).
