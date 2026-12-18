from dataclasses import dataclass
from uuid import UUID

from moderation.domain.assessment import ViolationCategory
from moderation.domain.decision import DecisionAction
from moderation.domain.model import ImageRef


@dataclass(frozen=True)
class SubmitPostCommand:
    image_ref: ImageRef
    caption: str


@dataclass(frozen=True)
class AssessPostCommand:
    case_id: UUID


@dataclass(frozen=True)
class DecideCaseCommand:
    case_id: UUID


@dataclass(frozen=True)
class RecordFeedbackCommand:
    case_id: UUID
    is_correct: bool
    corrected_action: DecisionAction | None = None
    corrected_category: ViolationCategory | None = None
    comment: str | None = None
