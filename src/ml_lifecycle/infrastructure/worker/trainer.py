from hashlib import sha256
from string import ascii_lowercase
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from ml_lifecycle.domain.errors import DomainError
from ml_lifecycle.domain.metrics import Metrics
from ml_lifecycle.domain.model_version import ModelVersion
from ml_lifecycle.infrastructure.persistence.models import ModelVersionRow
from ml_lifecycle.infrastructure.persistence.repositories import (
    SqlModelVersionRepository,
    SqlTrainingRunRepository,
    lock_registry,
)
from shared.contracts import load_contract
from shared.persistence import utc_now


def stub_metrics(training_run_id: UUID) -> Metrics:
    """Use a stable score and a small precision/recall spread from the run UUID."""
    digest = sha256(training_run_id.bytes).digest()
    score = 0.70 + 0.20 * int.from_bytes(digest[:4], "big") / (2**32 - 1)
    spread = 0.03 * digest[4] / 255
    return Metrics(
        f1_macro=round(score, 4),
        precision=round(score + spread, 4),
        recall=round(score - spread, 4),
        auc=round(score + 0.05, 4),
    )


def run_smoke_tests(model_version: ModelVersion) -> None:
    model_version.validate_version()
    if not isinstance(model_version.metrics, Metrics):
        raise DomainError("Bundle metrics are missing")
    try:
        categories = load_contract("categories.v1.json")
        schema = load_contract("assess.v1.schema.json")
        required = schema["$defs"]["ViolationCategory"]["enum"]
        if (
            categories["version"] != "categories.v1"
            or not required
            or not set(required).issubset(categories["categories"])
        ):
            raise DomainError("Required assessment categories are missing")
    except (OSError, KeyError, ValueError, TypeError) as exc:
        raise DomainError("Invalid category or assessment contract") from exc


def run_stub_training(session: Session, training_run_id: UUID) -> ModelVersion:
    """Register the first available daily bundle and finish its run atomically."""
    lock_registry(session)
    runs = SqlTrainingRunRepository(session)
    run = runs.get(training_run_id)
    if run is None:
        raise DomainError("Unknown training run")
    now = utc_now()
    prefix = f"bundle-{now.date()}-"
    used = set(
        session.scalars(
            select(ModelVersionRow.version).where(
                ModelVersionRow.version.startswith(prefix)
            )
        )
    )
    for letter in ascii_lowercase:
        version = prefix + letter
        if version not in used:
            break
    else:
        raise DomainError("All 26 bundle versions for this UTC day are in use")

    model = ModelVersion(
        version=version,
        training_run_id=run.id,
        artifact_path=f"s3://stub/{version}",
        metrics=stub_metrics(run.id),
        registered_at=now,
    )
    run_smoke_tests(model)
    run.complete(model.metrics)
    SqlModelVersionRepository(session).save(model)
    runs.save(run)
    session.flush()
    return model
