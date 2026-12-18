from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ml_lifecycle.application import registry
from ml_lifecycle.domain.model_version import BUNDLE_PATTERN, ModelStage, ModelVersion
from ml_lifecycle.infrastructure.persistence.repositories import (
    SqlModelVersionRepository,
    lock_registry,
)
from ml_lifecycle.infrastructure.worker.trainer import run_smoke_tests
from shared.observability import ml

from ..auth import current_admin, current_role
from ..deps import current_champion, require_session
from ..schemas import (
    ModelInfoResponse,
    ModelListResponse,
    ModelVersionResponse,
    PromoteRequest,
    PromoteResponse,
    ViolationCategory,
)

router = APIRouter(prefix="/v1")


@router.get("/models", dependencies=[Depends(current_role)])
def list_models(
    stage: ModelStage | None = None,
    cursor: str | None = Query(None, pattern=BUNDLE_PATTERN),
    limit: int = Query(50, ge=1, le=200),
    session: Session = Depends(require_session),
) -> ModelListResponse:
    items = SqlModelVersionRepository(session).list(stage, cursor, limit + 1)
    return ModelListResponse(
        items=items[:limit],
        next_cursor=items[limit - 1].version if len(items) > limit else None,
    )


@router.post("/models/{version}/promote", dependencies=[Depends(current_admin)])
def promote_model(
    version: str, body: PromoteRequest, session: Session = Depends(require_session)
) -> PromoteResponse:
    with session.begin():
        lock_registry(session)
        target, previous = registry.promote(
            SqlModelVersionRepository(session), version, run_smoke_tests
        )
    ml.event("model_promoted", version=target.version, previous=previous)
    return PromoteResponse(
        version=version,
        stage=target.stage,
        promoted_at=target.promoted_at,
        previous_champion=previous,
    )


@router.post("/models/{version}/retire", dependencies=[Depends(current_admin)])
def retire_model(
    version: str, session: Session = Depends(require_session)
) -> ModelVersionResponse:
    with session.begin():
        lock_registry(session)
        target = registry.retire(SqlModelVersionRepository(session), version)
    ml.event("model_retired", version=target.version)
    return ModelVersionResponse.model_validate(target)


@router.get("/model-info", dependencies=[Depends(current_role)])
def model_info(
    champion: ModelVersion | None = Depends(current_champion),
) -> ModelInfoResponse:
    return ModelInfoResponse(
        champion=champion,
        categories=[category.value for category in ViolationCategory],
        degraded=champion is None,
    )
