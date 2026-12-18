from typing import Protocol
from uuid import UUID

from .drift import DriftReport
from .model_version import ModelStage, ModelVersion
from .training_run import TrainingRun


class ModelVersionRepository(Protocol):
    def get(self, version: str) -> ModelVersion | None: ...
    def save(self, model: ModelVersion) -> None: ...
    def champion(self) -> ModelVersion | None: ...

    def list(
        self,
        stage: ModelStage | None = None,
        cursor: str | None = None,
        limit: int | None = None,
    ) -> list[ModelVersion]: ...


class TrainingRunRepository(Protocol):
    def get(self, run_id: UUID) -> TrainingRun | None: ...
    def save(self, run: TrainingRun) -> None: ...


class DriftReportRepository(Protocol):
    def save(self, report: DriftReport) -> None: ...
