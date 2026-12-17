# post-checker

## Prerequisites

- Python 3.10 or 3.11 with `venv` and pip
- Make
- Docker with Compose v2 to run the services together

## Setup

From the repository root, run `make install`. It creates `.venv/` alongside `src/`,
installs the runtime and development dependencies, and installs the project in
editable mode.

## Tests, lint, and formatting

```sh
make test
make lint
make format
```

The smoke tests run in memory without Docker, PostgreSQL, or Torch.
To check formatting without changing files, run `.venv/bin/ruff format --check src tests`.

## Docker Compose

```sh
make config  # Validate the Compose configuration
make up      # Build and start all three services
make down    # Stop and remove the containers
```

## Local ports

| Service | Address |
| --- | --- |
| Moderation API | http://127.0.0.1:8000 |
| ML service | http://127.0.0.1:8001 |
| PostgreSQL 16 | `127.0.0.1:5432` |

Check either API with `GET /v1/health` or `GET /v1/ready`.
