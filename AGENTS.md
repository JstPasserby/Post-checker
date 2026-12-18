## Repo naming
Project name: post-checker
Python packages (under src/):
- moderation
- ml_lifecycle
- shared

## Shared code
- `shared/kernel` is pure and must not perform file I/O.
- Code elsewhere in `shared/` may include adapters that perform I/O, such as `shared/contracts.py`.
- Domain packages may import only `shared.kernel` and its submodules from `shared`. Imports from `shared.contracts` and other adapters are forbidden.

## Dependencies and tooling
- Dependencies: requirements.txt (runtime), requirements-dev.txt (dev)
- Tool config / packaging: pyproject.toml (tool config + setuptools src layout only)
- Install: python -m venv .venv && source .venv/bin/activate && pip install -r requirements-dev.txt && pip install -e .
- Tests: pytest
- Lint: ruff check src tests
- Format: ruff format
- Pre-commit: .pre-commit-config.yaml

## Docs paths (use these exact paths)
- docs/architecture.md
- docs/domain.md
- docs/db.md                 (persistence / ER)
- docs/processes.md          (BPMN)
- docs/sequences.md
- docs/images/               (exported PNG/SVG)
- docs/adr/

## Contracts
- contracts/categories.v1.json         (hand-written shared enum)
- contracts/assess.v1.schema.json      (generated from ml_lifecycle Pydantic models)
- contracts/feedback_export.v1.schema.json (generated from moderation export serializers)

## Commands
- pytest
- ruff check src tests
- ruff format --check src tests
- docker compose up --build
- docker compose config
