# post-checker

post-checker moderates posts that pair an image with a caption. It records which model bundle scored a post, which policy produced the decision, and how a moderator corrected it. Those corrections feed a drift check that can register a new candidate for admin review. A promoted model bundle can combine a fine-tuned text classifier and zero-shot CLIP. Automated retraining remains a stub.

## Fresh clone and first run

Use Git, Python 3.10–3.12, Make, curl and Docker with BuildKit and Compose v2.24.4+ on Linux or WSL. Check that the Docker engine is running and local ports 8000, 8001 and 8501 are free. The first build downloads images and CPU dependencies. The submission branch is `dev`.

```sh
git clone --branch dev https://github.com/JstPasserby/Post-checker.git post-checker
cd post-checker
docker compose version
make demo-stub
```

Open [Post Checker](http://localhost:8501) and select **Try sample** then **Analyze Post**. Stub mode returns deterministic test scores and needs no dataset, checkpoints, host virtual environment or pre-existing credentials. Compose installs the application dependencies inside the images. The dashboard reads the committed aggregate metrics. For logs use `make demo-logs`. Stop this demo with `make demo-down` when finished.

Use a single demo per machine with the default settings. All checkouts use the same demo project name and ports. Running a different demo target switches that stack. To test alongside an active demo, use the isolated `make e2e` target described below.

## University acceptance

Start with the [requirements matrix](docs/requirements-traceability.md) and [evaluation report](docs/project-evaluation.md). The [design patterns](docs/design-patterns.md), [defense guide](docs/defense.md), [logs and metrics guide](docs/observability.md) and [Git submission checklist](docs/submission-checklist.md) cover the implementation and rehearsal.

Run from the repository root with Python 3.10–3.12, Make, Docker with BuildKit, Compose v2.24.4+ (for `!override`) and curl. Allow network access for initial package and image downloads. On a CPU laptop, install the CPU wheel before `make install`. Reuse an existing project environment if already installed.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
make install
make e2e
# Optional, requires the local checkpoints described below
make e2e-real
```

Both targets regenerate OpenAPI locally and exercise the Compose application over HTTP with temporary credentials, uploads, database storage and loopback ports. Each removes its own test stack on exit. On a memory-constrained laptop stop a running demo with `make demo-down` first. Run the targets sequentially.

- **Stub** expects seven passes including feedback delivery, promotion and recovery from an interrupted ML service.
- **Real** expects five passes and two intentional skips for registry mutation and outage injection. It verifies four fused signals from bundle B. Missing artifacts fail preflight. Each run prints startup time, warm post samples and a container resource snapshot.

For the live presentation, start the demo below. Use `make monitor` for optional [Prometheus targets](http://localhost:9090/targets), `make demo-metrics` for both authenticated counter endpoints and `make demo-logs` for the log stream.

## Dashboard demo

Use Python 3.10+, Make and Docker Compose v2 with BuildKit. From the repository root choose **one** of these commands. The first build needs internet access for images and Python packages.

```sh
make demo-real
# Alternatively, run without any trained weights
make demo-stub
```

Wait for the ready message, then open [Post Checker](http://localhost:8501). Click **Try sample** and **Analyze Post**. See the [five-minute walkthrough](docs/demo.md). Use `make demo-logs` to follow logs and `make demo-down` to stop without deleting volumes. To switch modes, run the other target and refresh the page.

- **Real mode** requires the full T8 `artifacts/bundles/bundle-2026-12-18-b/` directory including the manifest, BERT tokenizer, `text/model.safetensors`, image and weighted fusion configs. Supply the corresponding `artifacts/pretrained/clip/` with `pytorch_model.bin`, model config, tokenizer and processor files. These ignored directories are mounted read-only. Inference uses one CPU process and offline checkpoint loading. After warm-up, a temporary image checks shared storage and real fused inference from the moderation container. The command reports success only if bundle B returns four fused signals in under eight seconds within three attempts. This leaves headroom for the ten-second post deadline. The probe creates no case. The experimental model is unsuitable for automatic enforcement.
- **Isolation** uses the `post-checker-demo` Compose project. The ML process creates a temporary SQLite registry, seeds B as champion only in real mode, then uses a read-only connection. The primary registry and both candidate bundles stay untouched. Stub mode has an empty registry. Both modes share the demo PostgreSQL and upload volumes. History can therefore show both kinds of cases. Feedback remains in the demo database and outbox. The demo runs no publisher, drift worker or administrator.
- **Ports** bind to loopback only. Streamlit uses 8501, moderation uses [8000](http://localhost:8000/v1/ready) and ML uses [8001](http://localhost:8001/v1/ready). PostgreSQL stays inside Compose. Stop any competing API stack before starting. Use `make demo-real FRONTEND_PORT=8502` if only 8501 is busy.
- **Credentials** are generated once in ignored `.env.demo.local` with a user key, a moderator key and a demo database password. Keep the file private and retain it alongside the named volumes. The frontend makes authenticated requests on behalf of everyone who can reach it. Use it on a trusted local machine only.
- **Resources** on this machine include about 599 MiB of model files and 1.94 GB of images before shared layers. Allow 4 GB RAM for Docker and at least 5 GB free disk for builds, uploads and data. Reserve additional memory for the browser. Allow several minutes for a cold start. CPU warm-up took about a minute in rehearsal. Compose allows a 150-second ML health check grace period and waits up to 300 seconds for services.

### Local frontend

For an independent Streamlit process with an existing API stack, export `DASHBOARD_USER_KEY` and `DASHBOARD_MODERATOR_KEY` matching the API roles. Set `MODERATION_API_URL` and `ML_API_URL` to base URLs without `/v1` if different from `http://127.0.0.1:8000` and `http://127.0.0.1:8001`. Run `make frontend` to install the separate frontend environment on first use and start Streamlit. Use `make frontend-install` to update dependencies.

To connect a local frontend to the running real demo on an additional port, use a subshell.

```sh
(
  . ./.env.demo.local
  export DASHBOARD_USER_KEY="$DEMO_USER_KEY" DASHBOARD_MODERATOR_KEY="$DEMO_MODERATOR_KEY"
  DEMO_MODE=real FRONTEND_PORT=8502 make frontend
)
```

Open [the local dashboard](http://localhost:8502). Set `DEMO_MODE=stub` for the stub demo. Leave it unset for other stacks. The dashboard checks signal version tags after analysis and indicates unknown modes. Compose configures its own mode and service URLs automatically.

### Limits and troubleshooting

- Use JPEG or PNG up to 10 MiB and a nonblank caption. The displayed duration covers dashboard requests. The case API returns combined scores only. Scores are uncalibrated. History shows up to 20 recent cases from at most 1,000 scanned summaries. The registry view lists up to 200 versions. There is no live drift API.
- For a 504, the dashboard retries once with the original key. After a persistent timeout, check readiness and logs, reduce CPU load and retry with the same inputs in the same session. Clearing the form or reloading the browser starts a new submission. For 401 or 403 verify server keys and roles. If a real startup fails, check both directories with `python3 scripts/demo_env.py --real` and inspect `make demo-logs`.
- **ML Experiments** uses only [aggregate results](frontend/experiments.json). To regenerate them from existing T8.1 diagnostics and metrics under `artifacts/t81/`, run `make export-experiments`. See [experimental protocol and limitations](docs/models/text-experiments.md). No training, raw comments or model files are needed for this view.

## Quickstart for the development APIs

This separate development stack provides a writable registry and worker without the dashboard. It shares host API ports with the demo, so run only one stack at a time. The image build uses uv in a temporary build stage to install the packages from `requirements.txt`. Keep local ports 5432, 8000 and 8001 free. From the repository root, run the following once for a fresh checkout.

```sh
test -f .env || cp .env.example .env
docker compose up --build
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

A fresh database has no champion. The ML service reports `degraded: true` and uses the fallback bundle for assessments. Stop the stack with `docker compose down`. The named PostgreSQL volume retains cases, feedback and registry data. The uploads volume persists across restarts and is mounted read-only in the ML service.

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
HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1 CLIP_SKIP=1 make test
make lint
.venv/bin/ruff format --check src tests
make export-schemas
git diff --exit-code HEAD -- contracts/
make export-openapi
```

Tests use SQLite and in-process HTTP clients by default. The offline command skips the pretrained CLIP smoke test. With the [local CLIP checkpoint](docs/models/README.md#checkpoint-preparation) available, run `HF_HUB_OFFLINE=1 make test` with `CLIP_SKIP` unset. The PostgreSQL integration test runs when `DATABASE_URL` points to PostgreSQL. Use an empty disposable database. The following Bash commands create a temporary server on a random loopback port and stop it on exit.

```bash
(
  set -eu
  export POSTGRES_PASSWORD=$(python3 -c 'import secrets; print(secrets.token_hex(24))')
  db=$(docker run --rm -d --tmpfs /var/lib/postgresql/data -p 127.0.0.1::5432 -e POSTGRES_PASSWORD postgres:16-alpine)
  trap 'docker stop "$db" >/dev/null' EXIT
  port=$(docker port "$db" 5432/tcp | cut -d: -f2)
  until docker exec "$db" pg_isready -h 127.0.0.1 -U postgres >/dev/null; do sleep 1; done
  export DATABASE_URL="postgresql+psycopg://postgres:$POSTGRES_PASSWORD@127.0.0.1:$port/postgres"
  HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1 CLIP_SKIP=1 make test
)
```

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

## Model bundles

### Dataset acquisition and preparation

Only offline training and recomputing experiments require raw data. For the exact historical input, obtain the original 50,000-row Parquet subset from its data custodian, put it at `data/civil_comments_50k.parquet` and compare `sha256sum data/civil_comments_50k.parquet` with the [text card](docs/models/text.md#data-and-labels). The original sampling procedure is unknown.

For an independent experiment, obtain the training split from the [Civil Comments catalog and download instructions](https://www.tensorflow.org/datasets/catalog/civil_comments). Export the labeled examples to CSV or Parquet, one row per comment, with `text`, `identity_attack`, `insult`, `sexual_explicit` and `threat`. Rename the source comment field to `text` if necessary. Keep label fractions in [0, 1]. The loader applies a 0.5 cutoff in the shared category order. Save this file under the ignored `data/` directory. A different sample will produce different metrics.

### Train and register a separate candidate

After installing the development dependencies, follow [checkpoint preparation](docs/models/README.md#checkpoint-preparation) to download the pinned BERT and CLIP files. From the repository root, choose a fresh version for each run. This example uses a new CSV, CPU training, weighted fusion and a separate local SQLite registry.

```sh
(
  set -eu
  D=data/civil_comments_train.csv
  B="artifacts/bundles/bundle-$(date -u +%F)-c"
  test -f "$D" && test ! -e "$B" || exit 1
  export HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2
  make text-diagnostics DATASET="$D" EXPERIMENT="$B"
  make train-text DATASET="$D" BUNDLE="$B" BASE=artifacts/pretrained/bert DEVICE=cpu
  make train-image BUNDLE="$B" CLIP_MODEL=artifacts/pretrained/clip
  make train-fusion BUNDLE="$B" DATASET=
  DATABASE_URL=sqlite:///artifacts/training.sqlite make register-bundle BUNDLE="$B"
)
```

Registration writes the manifest and creates a candidate. The real demo specifically requires the original bundle B and local CLIP files described under [Dashboard demo](#dashboard-demo). A new candidate leaves that demo unchanged. For a writable registry and manual promotion see [serving](docs/models/README.md#serving).

Follow the [model cards and training instructions](docs/models/README.md) to prepare a local bundle. The measured CPU candidate had low recall for rare categories and false positives on plain images. It remains a candidate.

Run `make bundle-demo` to register an image-only candidate offline. The command uses a local SQLite registry unless you specify `DATABASE_URL`. Inference requires CLIP weights. Set `CLIP_SKIP=1` for tests without the pretrained CLIP download.

See [text experiments](docs/models/text-experiments.md) for measured TF-IDF and transformer comparisons, leakage checks, classification cutoffs and reproducible commands. [Model warm-up](docs/models/README.md#readiness-and-warm-up) runs by default. An unavailable active bundle returns HTTP 503 on readiness and assessment.

## What is stubbed

- **Inference fallback.** Without a champion or with `USE_STUB=1`, the ML service hashes the image digest, caption and category. Look for `stub-v1` in the signals. See [ADR-0008](docs/adr/0008-late-fusion-for-mvp.md) and [ADR-0009](docs/adr/0009-finetune-pretrained-models.md).
- **Identity.** Environment-configured bearer keys grant roles. There are no user accounts or token expiry. See [ADR-0011](docs/adr/0011-api-keys-identity-out-of-scope.md).
- **Retraining.** Drift uses actual ingested corrections. The trainer derives metrics from a run UUID and records a placeholder artifact path. Local training and registration are separate from this automated workflow. See [ADR-0017](docs/adr/0017-model-promotion-rules.md).
- **Assessment timing.** Moderation waits up to ten seconds for synchronous assessment. HTTP 202 with polling for assessment is out of scope. See [ADR-0010](docs/adr/0010-sync-assessment-with-timeout.md).
