import json
from collections.abc import Callable
from hashlib import sha256
from uuid import UUID

from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from moderation.application.errors import MLServiceUnavailable
from moderation.domain.errors import AssessmentContractError
from moderation.infrastructure.persistence.models import IdempotencyKeyRow
from moderation.infrastructure.persistence.repositories import claim_idempotency_key

from .errors import IdempotencyConflict, problem_body


def create_once(
    session: Session,
    route: str,
    key: UUID,
    body: BaseModel,
    create: Callable[[IdempotencyKeyRow], BaseModel],
) -> Response:
    """Reserve a route-scoped key before doing any work in the request transaction."""
    encoded = json.dumps(
        body.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
    )
    digest = sha256(encoded.encode()).hexdigest()
    entry = claim_idempotency_key(session, route, key, digest)
    if entry.request_hash != digest:
        raise IdempotencyConflict
    if entry.response_status is not None:
        payload, status = entry.response_body, entry.response_status
    else:
        try:
            payload = create(entry).model_dump(mode="json")
        except (AssessmentContractError, MLServiceUnavailable) as exc:
            # Commit the failed case and its key, leaving both response fields NULL.
            payload = problem_body(route, exc)
            status = payload["status"]
        else:
            status = 201
            entry.response_body = payload
            entry.response_status = status
        session.flush()
    # JSONB may reorder keys. Serialize both first responses and replays identically.
    return Response(
        json.dumps(payload, sort_keys=True, separators=(",", ":")),
        status_code=status,
        media_type="application/problem+json" if status >= 400 else "application/json",
    )
