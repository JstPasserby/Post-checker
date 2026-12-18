from contextlib import contextmanager
from datetime import datetime, timezone

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import StatementError
from sqlalchemy.orm import Session

from moderation.infrastructure.persistence.db import (
    create_moderation_schema,
    get_session,
)
from moderation.infrastructure.persistence.models import Base, OutboxRow


def test_schema_setup_is_idempotent_and_scoped(engine):
    create_moderation_schema(engine)
    tables = inspect(engine).get_table_names(schema="moderation")
    assert set(tables) == {
        "moderation_case",
        "signal",
        "decision",
        "feedback",
        "outbox",
        "idempotency_keys",
    }
    for table in Base.metadata.tables.values():
        assert table.schema == "moderation"
        for fk in table.foreign_keys:
            assert fk.column.table.schema == "moderation"


def test_session_dependency_commits_and_rolls_back(engine):
    request_session = contextmanager(get_session)
    payload = {"case_id": "123", "feedback": {"is_correct": True}}
    with request_session() as session:
        session.add(OutboxRow(event_type="FeedbackRecorded", payload=payload))

    with pytest.raises(RuntimeError, match="request failed"):
        with request_session() as session:
            session.add(OutboxRow(event_type="FeedbackRecorded", payload={}))
            session.flush()
            raise RuntimeError("request failed")

    with Session(engine) as session:
        event = session.scalars(select(OutboxRow)).one()
        assert event.payload == payload
        assert event.created_at.tzinfo is timezone.utc
        assert event.published_at is None


def test_naive_timestamp_is_rejected(engine):
    with Session(engine) as session:
        session.add(
            OutboxRow(
                event_type="FeedbackRecorded",
                payload={},
                published_at=datetime(2026, 1, 2),
            )
        )
        with pytest.raises(StatementError, match="timezone-aware"):
            session.flush()
