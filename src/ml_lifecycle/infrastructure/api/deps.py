from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from ml_lifecycle.domain.model_version import ModelVersion
from ml_lifecycle.infrastructure.persistence.db import get_session
from ml_lifecycle.infrastructure.persistence.repositories import (
    SqlModelVersionRepository,
)


def require_session(session: Session | None = Depends(get_session)) -> Session:
    if session is None:
        raise HTTPException(503, "ML storage is not configured.")
    return session


def current_champion(
    session: Session | None = Depends(get_session),
) -> ModelVersion | None:
    if session is None:
        return None
    return SqlModelVersionRepository(session).champion()
