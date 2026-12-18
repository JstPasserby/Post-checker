from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StrictBool

from moderation.domain.assessment import Assessment, ViolationCategory
from moderation.domain.decision import Decision, DecisionAction
from moderation.domain.model import CaseStatus


class APIModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", from_attributes=True, protected_namespaces=()
    )


class ImageRef(APIModel):
    storage_key: str
    sha256: str


class UploadResponse(ImageRef):
    expires_at: datetime


class PostCreate(APIModel):
    image_ref: ImageRef
    caption: str


class CaseListItem(APIModel):
    case_id: UUID
    status: CaseStatus
    created_at: datetime


class PostResponse(CaseListItem):
    decision: Decision | None


class CaseListResponse(APIModel):
    items: list[CaseListItem]
    next_cursor: UUID | None


class FeedbackCreate(APIModel):
    case_id: UUID
    is_correct: StrictBool
    corrected_action: DecisionAction | None = None
    corrected_category: ViolationCategory | None = None
    comment: str | None = None


class FeedbackResponse(APIModel):
    feedback_id: UUID
    created_at: datetime


class FeedbackSummary(FeedbackResponse):
    is_correct: bool
    corrected_category: ViolationCategory | None


class CaseResponse(APIModel):
    case_id: UUID
    status: CaseStatus
    assessment: Assessment | None
    decision: Decision | None
    feedback: list[FeedbackSummary]
