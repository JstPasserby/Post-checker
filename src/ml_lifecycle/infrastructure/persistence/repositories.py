from dataclasses import asdict
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ml_lifecycle.domain.drift import DriftReport
from ml_lifecycle.domain.errors import DomainError
from ml_lifecycle.domain.metrics import Metrics
from ml_lifecycle.domain.model_version import ModelStage, ModelVersion
from ml_lifecycle.domain.training_run import RunStatus, TrainingRun

from .models import DriftReportRow, ModelVersionRow, TrainingRunRow


def lock_registry(session: Session) -> None:
    """Serialize registry writers, including the first promotion with no champion."""
    connection = session.connection()
    if connection.dialect.name == "postgresql":
        session.execute(
            text("LOCK TABLE ml_lifecycle.model_version IN SHARE ROW EXCLUSIVE MODE")
        )
    elif connection.dialect.name == "sqlite":
        if not connection.connection.driver_connection.in_transaction:
            connection.exec_driver_sql("BEGIN IMMEDIATE")


def _metrics(data: dict) -> Metrics:
    try:
        return Metrics(**data)
    except TypeError as exc:
        raise DomainError("Invalid or missing metrics fields") from exc


def _model(row: ModelVersionRow) -> ModelVersion:
    return ModelVersion(
        version=row.version,
        training_run_id=row.training_run_id,
        artifact_path=row.artifact_path,
        metrics=_metrics(row.metrics),
        stage=ModelStage(row.stage),
        registered_at=row.registered_at,
        promoted_at=row.promoted_at,
    )


class SqlModelVersionRepository:
    def __init__(self, session: Session):
        self.session = session

    def get(self, version: str) -> ModelVersion | None:
        row = self.session.get(ModelVersionRow, version)
        return _model(row) if row else None

    def save(self, model: ModelVersion) -> None:
        self.session.merge(
            ModelVersionRow(
                version=model.version,
                training_run_id=model.training_run_id,
                artifact_path=model.artifact_path,
                metrics=asdict(model.metrics),
                stage=model.stage.value,
                registered_at=model.registered_at,
                promoted_at=model.promoted_at,
            )
        )

    def champion(self) -> ModelVersion | None:
        row = self.session.scalar(
            select(ModelVersionRow)
            .where(ModelVersionRow.stage == ModelStage.CHAMPION)
            .order_by(
                ModelVersionRow.promoted_at.desc().nulls_last(),
                ModelVersionRow.version.desc(),
            )
            .limit(1)
        )
        return _model(row) if row else None

    def list(
        self,
        stage: ModelStage | None = None,
        cursor: str | None = None,
        limit: int | None = None,
    ) -> list[ModelVersion]:
        query = select(ModelVersionRow)
        if stage is not None:
            query = query.where(ModelVersionRow.stage == stage)
        if cursor is not None:
            query = query.where(ModelVersionRow.version > cursor)
        query = query.order_by(ModelVersionRow.version).limit(limit)
        return [_model(row) for row in self.session.scalars(query)]


class SqlTrainingRunRepository:
    def __init__(self, session: Session):
        self.session = session

    def get(self, run_id: UUID) -> TrainingRun | None:
        row = self.session.get(TrainingRunRow, run_id)
        if row is None:
            return None
        return TrainingRun(
            id=row.id,
            dataset_version=row.dataset_version,
            config=row.config,
            status=RunStatus(row.status),
            metrics=_metrics(row.metrics) if row.metrics is not None else None,
            started_at=row.started_at,
            finished_at=row.finished_at,
        )

    def save(self, run: TrainingRun) -> None:
        self.session.merge(
            TrainingRunRow(
                id=run.id,
                dataset_version=run.dataset_version,
                config=run.config,
                status=run.status.value,
                metrics=asdict(run.metrics) if run.metrics else None,
                started_at=run.started_at,
                finished_at=run.finished_at,
            )
        )


class SqlDriftReportRepository:
    def __init__(self, session: Session):
        self.session = session

    def save(self, report: DriftReport) -> None:
        self.session.add(DriftReportRow(**asdict(report)))
