from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException
from jsonschema import Draft202012Validator, FormatChecker, ValidationError
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from ml_lifecycle.infrastructure.api.auth import current_service
from ml_lifecycle.infrastructure.api.deps import require_session
from ml_lifecycle.infrastructure.persistence.models import FeedbackIngestRow
from shared.contracts import load_contract
from shared.observability import ml

router = APIRouter()
formats = FormatChecker()


@formats.checks("date-time", raises=ValueError)
def valid_datetime(value: object) -> bool:
    # jsonschema's date-time checker otherwise requires an optional dependency.
    if isinstance(value, str):
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    return True


schema = load_contract("feedback_export.v1.schema.json")
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema, format_checker=formats)


def validated_batch(body: Any = Body(...)) -> dict:
    try:
        validator.validate(body)
    except ValidationError as exc:
        raise HTTPException(422, f"Invalid feedback export at {exc.json_path}") from exc
    return body


@router.post(
    "/v1/ingest/feedback", status_code=202, dependencies=[Depends(current_service)]
)
def ingest_feedback(
    batch: dict = Depends(validated_batch), session: Session = Depends(require_session)
) -> dict:
    insert = (
        sqlite_insert
        if session.get_bind().dialect.name == "sqlite"
        else postgres_insert
    )
    errors = []
    for index, record in enumerate(batch["records"]):
        statement = (
            insert(FeedbackIngestRow)
            .values(
                feedback_id=UUID(record["feedback_id"]),
                case_id=UUID(record["case_id"]),
                payload=record,
            )
            .on_conflict_do_nothing(index_elements=["feedback_id"])
            .returning(FeedbackIngestRow.id)
        )
        if session.scalar(statement) is None:
            errors.append({"record_index": index, "reason": "duplicate"})
    # Commit before acknowledging delivery so a failed commit cannot retire the outbox.
    session.commit()
    ml.event(
        "feedback_ingested",
        accepted=len(batch["records"]) - len(errors),
        duplicates=len(errors),
    )
    return {
        "accepted": len(batch["records"]) - len(errors),
        "rejected": len(errors),
        "errors": errors,
    }
