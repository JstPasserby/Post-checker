from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from moderation.domain.assessment import Assessment, Signal, ViolationCategory
from moderation.domain.decision import DecisionAction, Severity
from moderation.domain.errors import InvalidTransition
from moderation.domain.events import FeedbackRecorded
from moderation.domain.model import Caption, CaseStatus, ImageRef, ModerationCase, Post
from moderation.domain.policy import Policy, Rule
from moderation.infrastructure.persistence.db import create_moderation_schema
from moderation.infrastructure.persistence.models import (
    Base,
    DecisionRow,
    FeedbackRow,
    ModerationCaseRow,
    SignalRow,
)
from moderation.infrastructure.persistence.repositories import (
    SqlCaseRepository,
    SqlFeedbackRepository,
)

POST = Post(ImageRef("photos/42.jpg", "a" * 64), Caption("A test caption"))
ASSESSMENT = Assessment(
    signals=(
        Signal(ViolationCategory.VIOLENCE, 0.65, "vision-v2"),
        Signal(ViolationCategory.HARASSMENT, 0.65, "text-v5"),
    ),
    model_bundle_version="bundle-v7",
    produced_at=datetime(
        2026, 1, 2, 3, 4, 5, 6789, tzinfo=timezone(timedelta(hours=3))
    ),
)
POLICY = Policy(
    "policy-v3", (Rule(ViolationCategory.VIOLENCE, 0.4, 0.8, Severity.HIGH),)
)


def test_decided_case_round_trip(engine):
    case = ModerationCase.submit(POST)
    case.attach_assessment(ASSESSMENT)
    case.decide(POLICY)

    with Session(engine) as session, session.begin():
        SqlCaseRepository(session).save(case)

    with Session(engine) as session:
        loaded = SqlCaseRepository(session).get(case.id)
        row = session.get(ModerationCaseRow, case.id)
        assert row.created_at.tzinfo is timezone.utc
        assert row.decided_at.tzinfo is timezone.utc
        assert row.decision.created_at == row.decided_at

    assert loaded.id == case.id
    assert loaded.post == case.post
    assert loaded.status == CaseStatus.DECIDED
    assert loaded.assessment == case.assessment
    assert loaded.assessment.produced_at.tzinfo is timezone.utc
    assert loaded.decision == case.decision
    with pytest.raises(InvalidTransition):
        loaded.decide(POLICY)
    with pytest.raises(InvalidTransition):
        loaded.close()
    loaded.start_review()
    assert loaded.status == CaseStatus.UNDER_REVIEW


def test_updates_preserve_signal_order_and_one_decision(engine):
    case = ModerationCase.submit(POST)
    with Session(engine) as session, session.begin():
        repository = SqlCaseRepository(session)
        repository.save(case)
        case.attach_assessment(ASSESSMENT)
        repository.save(case)
        case.decide(POLICY)
        case.start_review()
        repository.save(case)
        row = session.get(ModerationCaseRow, case.id)
        created_at = row.created_at
        decision_id = row.decision.id
        signal_ids = [s.id for s in row.signals]

    with Session(engine) as session, session.begin():
        repository = SqlCaseRepository(session)
        loaded = repository.get(case.id)
        assert loaded.status == CaseStatus.UNDER_REVIEW
        correction = replace(loaded.decision, action=DecisionAction.ALLOW)
        loaded.override(correction, "Moderator confirmed")
        repository.save(loaded)
        loaded.close()
        repository.save(loaded)

    with Session(engine) as session:
        closed = SqlCaseRepository(session).get(case.id)
        assert closed.status == CaseStatus.CLOSED
        assert closed.assessment == ASSESSMENT
        assert closed.decision == loaded.decision
        assert session.get(ModerationCaseRow, case.id).created_at == created_at
        assert session.scalars(select(DecisionRow.id)).one() == decision_id
        assert (
            list(session.scalars(select(SignalRow.id).order_by(SignalRow.id)))
            == signal_ids
        )
        with pytest.raises(InvalidTransition):
            closed.start_review()


def test_missing_case_returns_none(engine):
    with Session(engine) as session:
        assert SqlCaseRepository(session).get(uuid4()) is None


def test_list_filters_by_status_and_excludes_cursor(engine):
    with Session(engine) as session, session.begin():
        repository = SqlCaseRepository(session)
        for number in (4, 1, 3, 2):
            case = ModerationCase.submit(POST, UUID(int=number))
            if number == 2:
                case.fail_assessment()
            repository.save(case)

    with Session(engine) as session:
        repository = SqlCaseRepository(session)
        page = repository.list(CaseStatus.PENDING, None, 2)
        assert [case.id.int for case in page] == [1, 3]
        remaining = repository.list(CaseStatus.PENDING, page[-1].id, 2)
        assert [case.id.int for case in remaining] == [4]
        assert repository.list(cursor=remaining[-1].id) == []
        failed = repository.get(UUID(int=2))
        assert failed.assessment is None
        assert failed.decision is None
        failed.retry()
        assert failed.status == CaseStatus.PENDING


def test_feedback_and_case_share_transaction(engine):
    case = ModerationCase.submit(POST)
    feedback = FeedbackRecorded(case.id, False, ViolationCategory.NSFW)
    with Session(engine) as session:
        SqlCaseRepository(session).save(case)
        SqlFeedbackRepository(session).save(feedback)
        session.rollback()

    with Session(engine) as session, session.begin():
        assert SqlCaseRepository(session).get(case.id) is None
        assert session.scalar(select(FeedbackRow)) is None
        SqlCaseRepository(session).save(case)
        SqlFeedbackRepository(session).save(feedback, moderator_id="moderator-1")

    with Session(engine) as session:
        row = session.scalars(select(FeedbackRow)).one()
        assert row.case_id == case.id
        assert row.is_correct is False
        assert row.corrected_label == "nsfw"
        assert row.moderator_id == "moderator-1"
        assert row.created_at.tzinfo is timezone.utc


def test_feedback_public_ids_are_unique_and_stable(engine):
    case = ModerationCase.submit(POST)
    with Session(engine) as session, session.begin():
        SqlCaseRepository(session).save(case)
        feedback = SqlFeedbackRepository(session)
        feedback.save(FeedbackRecorded(case.id, True))
        feedback.save(FeedbackRecorded(case.id, True))
        ids = [row.public_id for row in feedback.for_case(case.id)]

    assert len(set(ids)) == 2
    assert all(public_id.version == 4 for public_id in ids)
    with Session(engine) as session:
        rows = SqlFeedbackRepository(session).for_case(case.id)
        assert [row.public_id for row in rows] == ids


def test_reusing_internal_feedback_id_generates_new_public_id(engine):
    case = ModerationCase.submit(POST)

    def insert_feedback():
        with Session(engine) as session, session.begin():
            SqlCaseRepository(session).save(case)
            SqlFeedbackRepository(session).save(FeedbackRecorded(case.id, True))
            row = session.scalars(select(FeedbackRow)).one()
            return row.id, row.public_id

    internal_id, original = insert_feedback()
    Base.metadata.drop_all(engine)
    create_moderation_schema(engine)
    reused_id, replacement = insert_feedback()
    assert reused_id == internal_id
    assert replacement != original
