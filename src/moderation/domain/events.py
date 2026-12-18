from dataclasses import dataclass
from uuid import UUID

from .assessment import ViolationCategory
from .decision import Decision


@dataclass(frozen=True)
class PostSubmitted:
    case_id: UUID


@dataclass(frozen=True)
class AssessmentCompleted:
    case_id: UUID
    model_bundle_version: str


@dataclass(frozen=True)
class ModerationDecided:
    case_id: UUID
    decision: Decision


@dataclass(frozen=True)
class FeedbackRecorded:
    case_id: UUID
    is_correct: bool
    corrected_label: ViolationCategory | None = None


DomainEvent = PostSubmitted | AssessmentCompleted | ModerationDecided | FeedbackRecorded
