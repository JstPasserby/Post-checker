import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from moderation.application.commands import RecordFeedbackCommand
from moderation.application.record_feedback import record_feedback
from moderation.domain.assessment import Assessment, Signal, ViolationCategory
from moderation.domain.decision import DecisionAction
from moderation.domain.model import Caption, ImageRef, ModerationCase, Post
from moderation.infrastructure.bus.inprocess import InProcessEventBus
from moderation.infrastructure.persistence.db import create_moderation_schema
from moderation.infrastructure.persistence.outbox import SqlOutbox
from moderation.infrastructure.persistence.repositories import (
    SqlCaseRepository,
    SqlFeedbackRepository,
)
from moderation.infrastructure.policy import PolicyLoader
from shared.contracts import CONTRACTS_DIR
from shared.persistence import utc_now


@pytest.fixture
def session():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def attach(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("ATTACH DATABASE ':memory:' AS moderation")

    create_moderation_schema(engine)
    try:
        with Session(engine) as db:
            yield db
    finally:
        engine.dispose()


@pytest.fixture
def add_feedback(session):
    cases = SqlCaseRepository(session)
    policy = PolicyLoader(CONTRACTS_DIR / "policy.v1.json").load()

    def add():
        post = Post(ImageRef("images/42", "a" * 64), Caption("Snow on the mountain"))
        case = ModerationCase.submit(post)
        case.attach_assessment(
            Assessment(
                (Signal(ViolationCategory.VIOLENCE, 0.98, "v1"),),
                "bundle-2025-01-01-a",
                utc_now(),
            )
        )
        case.decide(policy)
        cases.save(case)
        record = record_feedback(
            RecordFeedbackCommand(
                case.id, False, DecisionAction.ALLOW, ViolationCategory.NSFW, "private"
            ),
            cases,
            SqlFeedbackRepository(session),
            SqlOutbox(session),
            InProcessEventBus(),
        )
        session.commit()
        return record

    return add
