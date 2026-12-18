from datetime import timezone
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field

from moderation.domain.assessment import ViolationCategory
from moderation.domain.decision import DecisionAction

UTCTimestamp = Annotated[
    AwareDatetime,
    AfterValidator(lambda value: value.astimezone(timezone.utc)),
    Field(
        json_schema_extra={
            "pattern": r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)$"
        }
    ),
]


class ExportModel(BaseModel):
    model_config = ConfigDict(extra="forbid", protected_namespaces=())


class ImageRef(ExportModel):
    storage_key: str
    sha256: str


class Original(ExportModel):
    decision: DecisionAction
    primary_category: ViolationCategory | None
    model_bundle_version: str = Field(min_length=1)


class Corrected(ExportModel):
    decision: DecisionAction | None
    category: ViolationCategory | None


class FeedbackExportRecord(ExportModel):
    feedback_id: UUID
    case_id: UUID
    image_ref: ImageRef
    caption: str
    original: Original
    corrected: Corrected
    is_correct: bool
    created_at: UTCTimestamp


class FeedbackExportBatch(ExportModel):
    schema_version: Literal["feedback_export.v1"]
    batch_id: UUID
    produced_at: UTCTimestamp
    records: list[FeedbackExportRecord] = Field(min_length=1)
