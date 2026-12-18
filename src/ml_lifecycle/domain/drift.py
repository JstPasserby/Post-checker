from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass(frozen=True)
class FeedbackRecord:
    is_correct: bool


def compute_feedback_disagreement(records: list[FeedbackRecord]) -> float:
    if not records:
        return 0.0
    return sum(not record.is_correct for record in records) / len(records)


@dataclass(frozen=True)
class DriftReport:
    metric_name: str
    value: float
    threshold: float
    recorded_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def breached(self) -> bool:
        return self.value > self.threshold
