from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from uuid import UUID

from .errors import DomainError
from .metrics import Metrics


class RunStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


@dataclass
class TrainingRun:
    id: UUID
    dataset_version: str
    config: dict
    status: RunStatus = RunStatus.PENDING
    metrics: Metrics | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    failure_reason: str | None = field(default=None, init=False)

    def __post_init__(self) -> None:
        self.status = RunStatus(self.status)

    def _require(self, status: RunStatus) -> None:
        if self.status != status:
            raise DomainError(f"Expected {status.value}, got {self.status.value}")

    def start(self) -> None:
        self._require(RunStatus.PENDING)
        self.status = RunStatus.RUNNING
        self.started_at = datetime.now(timezone.utc)

    def complete(self, metrics: Metrics) -> None:
        self._require(RunStatus.RUNNING)
        if not isinstance(metrics, Metrics):
            raise DomainError("Completion requires metrics")
        self.status = RunStatus.COMPLETED
        self.metrics = metrics
        self.finished_at = datetime.now(timezone.utc)

    def fail(self, reason: str) -> None:
        self._require(RunStatus.RUNNING)
        self.status = RunStatus.FAILED
        self.failure_reason = reason
        self.finished_at = datetime.now(timezone.utc)
