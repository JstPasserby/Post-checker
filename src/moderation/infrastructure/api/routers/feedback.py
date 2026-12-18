from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from moderation.application.commands import RecordFeedbackCommand
from moderation.application.record_feedback import record_feedback
from moderation.domain.ports import EventPublisher
from moderation.infrastructure.persistence.models import IdempotencyKeyRow
from moderation.infrastructure.persistence.outbox import SqlOutbox
from moderation.infrastructure.persistence.repositories import (
    SqlCaseRepository,
    SqlFeedbackRepository,
)

from .. import deps
from ..idempotency import create_once
from ..schemas import FeedbackCreate, FeedbackResponse

router = APIRouter(dependencies=[Depends(deps.require_moderator)])


@router.post("/feedback", response_model=FeedbackResponse, status_code=201)
def create_feedback(
    request: Request,
    body: FeedbackCreate,
    key: UUID = Depends(deps.create_key),
    session: Session = Depends(deps.get_session),
    cases: SqlCaseRepository = Depends(deps.get_case_repo),
    feedback: SqlFeedbackRepository = Depends(deps.get_feedback_repo),
    bus: EventPublisher = Depends(deps.get_event_bus),
) -> Response:
    def create(_entry: IdempotencyKeyRow) -> FeedbackResponse:
        record = record_feedback(
            RecordFeedbackCommand(**body.model_dump()),
            cases,
            feedback,
            SqlOutbox(session),
            bus,
        )
        return FeedbackResponse(
            feedback_id=record.feedback_id, created_at=record.created_at
        )

    return create_once(session, request.url.path, key, body, create)
