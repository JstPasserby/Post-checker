import os
from functools import lru_cache
from pathlib import Path
from uuid import UUID

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from moderation.domain.events import ModerationDecided
from moderation.infrastructure.bus.inprocess import InProcessEventBus, log_decision
from moderation.infrastructure.ml_client.acl import AssessmentACL
from moderation.infrastructure.persistence.db import get_session
from moderation.infrastructure.persistence.repositories import (
    SqlCaseRepository,
    SqlFeedbackRepository,
)
from moderation.infrastructure.policy import PolicyLoader
from shared.contracts import CONTRACTS_DIR

from .errors import Forbidden, InvalidIdempotencyKey, NotAuthenticated


def current_user(authorization: str | None = Header(None)) -> str:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise NotAuthenticated
    for entry in os.getenv("API_KEYS", "").split(","):
        key, _, role = entry.strip().partition(":")
        if key == token and role in {"user", "moderator"}:
            return role
    raise NotAuthenticated


def require_user(role: str = Depends(current_user)) -> None:
    if role != "user":
        raise Forbidden


def require_moderator(role: str = Depends(current_user)) -> None:
    if role != "moderator":
        raise Forbidden


def create_key(
    idempotency_key: str | None = Header(None), content_type: str = Header("")
) -> UUID:
    if content_type.partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Use application/json for this request.")
    try:
        return UUID(idempotency_key or "")
    except ValueError as exc:
        raise InvalidIdempotencyKey from exc


def get_case_repo(session: Session = Depends(get_session)) -> SqlCaseRepository:
    return SqlCaseRepository(session)


def get_feedback_repo(session: Session = Depends(get_session)) -> SqlFeedbackRepository:
    return SqlFeedbackRepository(session)


def get_assessment_provider() -> AssessmentACL:
    return AssessmentACL()


@lru_cache(maxsize=1)
def get_event_bus() -> InProcessEventBus:
    bus = InProcessEventBus()
    bus.subscribe(ModerationDecided, log_decision)
    return bus


@lru_cache(maxsize=1)
def get_policy_loader() -> PolicyLoader:
    return PolicyLoader(
        Path(os.getenv("POLICY_PATH", CONTRACTS_DIR / "policy.v1.json"))
    )
