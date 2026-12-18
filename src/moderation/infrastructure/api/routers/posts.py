from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from moderation.application.assess_post import assess_post
from moderation.application.commands import (
    AssessPostCommand,
    DecideCaseCommand,
    SubmitPostCommand,
)
from moderation.application.decide_case import decide_case
from moderation.application.submit_post import submit_post
from moderation.domain.model import ImageRef
from moderation.domain.ports import AssessmentProvider, EventPublisher
from moderation.infrastructure.persistence.models import IdempotencyKeyRow
from moderation.infrastructure.persistence.repositories import SqlCaseRepository
from moderation.infrastructure.policy import PolicyLoader

from .. import deps
from ..idempotency import create_once
from ..schemas import PostCreate, PostResponse

router = APIRouter(dependencies=[Depends(deps.require_user)])


@router.post("/posts", response_model=PostResponse, status_code=201)
def create_post(
    request: Request,
    body: PostCreate,
    key: UUID = Depends(deps.create_key),
    session: Session = Depends(deps.get_session),
    cases: SqlCaseRepository = Depends(deps.get_case_repo),
    provider: AssessmentProvider = Depends(deps.get_assessment_provider),
    policies: PolicyLoader = Depends(deps.get_policy_loader),
    bus: EventPublisher = Depends(deps.get_event_bus),
) -> Response:
    def create(entry: IdempotencyKeyRow) -> PostResponse:
        if entry.case_id is None:
            command = SubmitPostCommand(
                ImageRef(**body.image_ref.model_dump()), body.caption
            )
            entry.case_id = submit_post(command, cases, bus).id
        assess_post(AssessPostCommand(entry.case_id), cases, provider, bus)
        decided = decide_case(DecideCaseCommand(entry.case_id), cases, policies, bus)
        return PostResponse(
            case_id=decided.id,
            status=decided.status,
            decision=decided.decision,
            created_at=cases.created_at(decided.id),
        )

    return create_once(session, request.url.path, key, body, create)
