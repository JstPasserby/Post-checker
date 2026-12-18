import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from uuid import UUID

from .errors import DomainError
from .metrics import Metrics

BUNDLE_PATTERN = r"^bundle-\d{4}-\d{2}-\d{2}-[a-z]$"


class ModelStage(str, Enum):
    CANDIDATE = "CANDIDATE"
    CHAMPION = "CHAMPION"
    REJECTED = "REJECTED"
    RETIRED = "RETIRED"


@dataclass
class ModelVersion:
    version: str
    training_run_id: UUID | None
    artifact_path: str
    metrics: Metrics
    stage: ModelStage = ModelStage.CANDIDATE
    registered_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    promoted_at: datetime | None = None
    rejection_reason: str | None = field(default=None, init=False)

    def __post_init__(self) -> None:
        self.validate_version()
        self.stage = ModelStage(self.stage)

    def validate_version(self) -> None:
        if not isinstance(self.version, str) or not re.fullmatch(
            BUNDLE_PATTERN, self.version
        ):
            raise DomainError("Invalid bundle version")

    def _require(self, stage: ModelStage) -> None:
        if self.stage != stage:
            raise DomainError(f"Expected {stage.value}, got {self.stage.value}")

    def promote(self) -> None:
        self._require(ModelStage.CANDIDATE)
        self.stage = ModelStage.CHAMPION
        self.promoted_at = datetime.now(timezone.utc)

    def reject(self, reason: str) -> None:
        self._require(ModelStage.CANDIDATE)
        self.rejection_reason = reason
        self.stage = ModelStage.REJECTED

    def retire(self) -> None:
        self._require(ModelStage.CHAMPION)
        self.stage = ModelStage.RETIRED
