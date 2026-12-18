from uuid import UUID

from fastapi import APIRouter, Depends, Query

from moderation.application.errors import require_case
from moderation.domain.model import CaseStatus
from moderation.infrastructure.persistence.repositories import (
    SqlCaseRepository,
    SqlFeedbackRepository,
    feedback_uuid,
)

from .. import deps
from ..schemas import CaseListResponse, CaseResponse, FeedbackSummary

router = APIRouter(dependencies=[Depends(deps.current_user)])


@router.get("/cases")
def list_cases(
    cursor: UUID | None = None,
    limit: int = Query(50, ge=1, le=200),
    status: CaseStatus | None = None,
    cases: SqlCaseRepository = Depends(deps.get_case_repo),
) -> CaseListResponse:
    rows = cases.list_summaries(status, cursor, limit + 1)
    return CaseListResponse(
        items=rows[:limit],
        next_cursor=rows[limit - 1].case_id if len(rows) > limit else None,
    )


@router.get("/cases/{case_id}")
def get_case(
    case_id: UUID,
    cases: SqlCaseRepository = Depends(deps.get_case_repo),
    feedback: SqlFeedbackRepository = Depends(deps.get_feedback_repo),
) -> CaseResponse:
    case = require_case(cases, case_id)
    return CaseResponse(
        case_id=case.id,
        status=case.status,
        assessment=case.assessment,
        decision=case.decision,
        feedback=[
            FeedbackSummary(
                feedback_id=feedback_uuid(row),
                created_at=row.created_at,
                is_correct=row.is_correct,
                corrected_category=row.corrected_label,
            )
            for row in feedback.for_case(case.id)
        ],
    )
