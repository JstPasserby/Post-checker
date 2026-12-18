from dataclasses import dataclass
from typing import TypedDict
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from moderation.infrastructure.persistence.models import (
    FeedbackRow,
    ModerationCaseRow,
    OutboxRow,
)
from shared.persistence import utc_now

from .schemas import (
    Corrected,
    FeedbackExportBatch,
    FeedbackExportRecord,
    ImageRef,
    Original,
)


class SkippedRow(TypedDict):
    outbox_id: int
    reason: str


@dataclass
class ExportResult:
    batch: FeedbackExportBatch | None
    exportable_outbox_ids: list[int]
    skipped: list[SkippedRow]


def _feedback_id(row: OutboxRow) -> UUID | None:
    value = row.payload.get("feedback_id") if isinstance(row.payload, dict) else None
    if not isinstance(value, str):
        return None
    try:
        return UUID(value)
    except ValueError:
        return None


def _record_or_reason(
    row: OutboxRow, feedback: FeedbackRow, case: ModerationCaseRow
) -> FeedbackExportRecord | str:
    if case.decision is None:
        return "missing_decision"
    if not (case.model_bundle_version or "").strip():
        return "missing_model_bundle_version"
    if not (case.caption or "").strip():
        return "missing_caption"
    if not (case.image_key or "").strip() or not (case.image_sha256 or "").strip():
        return "missing_image_ref"

    try:
        return FeedbackExportRecord(
            feedback_id=feedback.public_id,
            case_id=case.id,
            image_ref=ImageRef(storage_key=case.image_key, sha256=case.image_sha256),
            caption=case.caption,
            original=Original(
                decision=case.decision.action,
                primary_category=case.decision.primary_category,
                model_bundle_version=case.model_bundle_version,
            ),
            corrected=Corrected(
                decision=row.payload.get("corrected_action"),
                category=feedback.corrected_label,
            ),
            is_correct=feedback.is_correct,
            created_at=feedback.created_at,
        )
    except ValidationError:
        # Never include input data from a validation error in the job's report.
        return "invalid_record"


def build_batch(session: Session, limit: int = 100) -> ExportResult:
    """Scan past incomplete rows until the batch is full or the outbox is exhausted."""
    if limit < 1:
        raise ValueError("limit must be positive")
    pending = (
        select(OutboxRow)
        .where(
            OutboxRow.event_type == "FeedbackRecorded",
            OutboxRow.published_at.is_(None),
        )
        .order_by(OutboxRow.id)
        .with_for_update(skip_locked=True)
    )
    records = []
    exportable_ids = []
    skipped: list[SkippedRow] = []
    page = pending
    while len(records) < limit:
        page_size = min(100, limit - len(records))
        rows = session.scalars(page.limit(page_size)).all()
        if not rows:
            break
        ids = [_feedback_id(row) for row in rows]
        sources = {
            feedback.public_id: (feedback, case)
            for feedback, case in session.execute(
                select(FeedbackRow, ModerationCaseRow)
                .join(ModerationCaseRow, FeedbackRow.case_id == ModerationCaseRow.id)
                .where(FeedbackRow.public_id.in_([i for i in ids if i is not None]))
            )
        }
        for row, feedback_id in zip(rows, ids):
            if feedback_id is None:
                result = "invalid_feedback_id"
            elif feedback_id not in sources:
                result = "missing_feedback"
            else:
                result = _record_or_reason(row, *sources[feedback_id])
            if isinstance(result, str):
                skipped.append({"outbox_id": row.id, "reason": result})
            else:
                records.append(result)
                exportable_ids.append(row.id)

        if len(rows) < page_size:
            break
        page = pending.where(OutboxRow.id > rows[-1].id)

    batch = None
    if records:
        batch = FeedbackExportBatch(
            schema_version="feedback_export.v1",
            batch_id=uuid4(),
            produced_at=utc_now(),
            records=records,
        )
    return ExportResult(batch, exportable_ids, skipped)
