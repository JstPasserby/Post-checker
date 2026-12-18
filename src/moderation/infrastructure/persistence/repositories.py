from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from moderation.application.commands import RecordFeedbackCommand
from moderation.application.record_feedback import FeedbackRecord
from moderation.domain.assessment import Assessment, Signal, ViolationCategory
from moderation.domain.decision import Decision, DecisionAction, Severity
from moderation.domain.events import FeedbackRecorded
from moderation.domain.model import Caption, CaseStatus, ImageRef, ModerationCase, Post

from .models import (
    DecisionRow,
    FeedbackRow,
    IdempotencyKeyRow,
    ModerationCaseRow,
    SignalRow,
    utc_now,
)


def claim_idempotency_key(
    session: Session, route: str, key: UUID, request_hash: str
) -> IdempotencyKeyRow:
    """Reserve a fresh key or lock its existing row until the request commits."""
    scoped_key = f"{route}:{key}"
    insert = (
        sqlite_insert
        if session.get_bind().dialect.name == "sqlite"
        else postgres_insert
    )
    session.execute(
        insert(IdempotencyKeyRow)
        .values(key=scoped_key, route=route, request_hash=request_hash)
        .on_conflict_do_nothing(index_elements=["key"])
    )
    # On PostgreSQL, a conflicting insert alone cannot serialize retries.
    # SQLite already holds the write lock from the insert.
    return session.scalars(
        select(IdempotencyKeyRow)
        .where(IdempotencyKeyRow.key == scoped_key)
        .with_for_update()
    ).one()


def _assessment_from_row(row: ModerationCaseRow) -> Assessment | None:
    if row.model_bundle_version is None:
        return None
    if row.assessment_produced_at is None:
        raise ValueError(f"Missing assessment timestamp for case {row.id}")
    return Assessment(
        signals=tuple(
            Signal(ViolationCategory(s.category), s.score, s.model_version)
            for s in row.signals
        ),
        model_bundle_version=row.model_bundle_version,
        produced_at=row.assessment_produced_at,
    )


def _decision_from_row(row: DecisionRow | None) -> Decision | None:
    if row is None:
        return None
    if row.primary_category is None or row.severity is None:
        raise ValueError(f"Incomplete decision for case {row.case_id}")
    return Decision(
        action=DecisionAction(row.action),
        primary_category=ViolationCategory(row.primary_category),
        severity=Severity(row.severity),
        reason=row.reason,
        policy_version=row.policy_version,
    )


def case_from_row(row: ModerationCaseRow) -> ModerationCase:
    post = Post(ImageRef(row.image_key, row.image_sha256), Caption(row.caption))
    case = ModerationCase(row.id, post)
    # Restore the snapshot without replaying commands or re-evaluating policy.
    case._assessment = _assessment_from_row(row)
    case._decision = _decision_from_row(row.decision)
    case._status = CaseStatus(row.status)
    return case


def case_to_row(
    case: ModerationCase, row: ModerationCaseRow | None = None
) -> ModerationCaseRow:
    if row is None:
        row = ModerationCaseRow(id=case.id)
    row.image_key = case.post.image_ref.storage_key
    row.image_sha256 = case.post.image_ref.sha256
    row.caption = case.post.caption.text
    row.status = case.status.value

    assessment = case.assessment
    if assessment != _assessment_from_row(row):
        row.model_bundle_version = (
            assessment.model_bundle_version if assessment else None
        )
        row.assessment_produced_at = assessment.produced_at if assessment else None
        row.signals = [
            SignalRow(
                category=s.category.value, score=s.score, model_version=s.model_version
            )
            for s in (assessment.signals if assessment else ())
        ]

    decision = case.decision
    if decision is None:
        row.decision = None
        row.decided_at = None
    elif decision != _decision_from_row(row.decision):
        row.decided_at = utc_now()
        if row.decision is None:
            row.decision = DecisionRow(created_at=row.decided_at)
        row.decision.action = decision.action.value
        row.decision.primary_category = decision.primary_category.value
        row.decision.severity = decision.severity.value
        row.decision.reason = decision.reason
        row.decision.policy_version = decision.policy_version
    return row


class SqlCaseRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def save(self, case: ModerationCase) -> None:
        row = self.session.get(ModerationCaseRow, case.id)
        self.session.add(case_to_row(case, row))
        self.session.flush()

    def get(self, case_id: UUID) -> ModerationCase | None:
        row = self.session.get(ModerationCaseRow, case_id)
        return case_from_row(row) if row is not None else None

    def created_at(self, case_id: UUID) -> datetime:
        return self.session.scalars(
            select(ModerationCaseRow.created_at).where(ModerationCaseRow.id == case_id)
        ).one()

    @staticmethod
    def _page(status: CaseStatus | None, cursor: UUID | None, limit: int):
        if limit < 1:
            raise ValueError("limit must be positive")
        model = ModerationCaseRow
        query = select(model)
        if status is not None:
            query = query.where(model.status == status.value)
        if cursor is not None:
            query = query.where(model.id > cursor)
        return query.order_by(model.id).limit(limit)

    def list_summaries(
        self, status: CaseStatus | None, cursor: UUID | None, limit: int
    ):
        model = ModerationCaseRow
        query = self._page(status, cursor, limit).with_only_columns(
            model.id.label("case_id"), model.status, model.created_at
        )
        return self.session.execute(query).all()

    def list(
        self,
        status: CaseStatus | None = None,
        cursor: UUID | None = None,
        limit: int = 100,
    ) -> list[ModerationCase]:
        """Return cases in UUID order, starting after the last returned case ID."""
        rows = self.session.scalars(self._page(status, cursor, limit))
        return [case_from_row(row) for row in rows]


class SqlFeedbackRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def save(
        self, feedback: FeedbackRecorded, *, moderator_id: str | None = None
    ) -> None:
        self._insert(feedback, moderator_id)

    def _insert(
        self, feedback: FeedbackRecorded, moderator_id: str | None
    ) -> FeedbackRow:
        label = feedback.corrected_label
        row = FeedbackRow(
            public_id=uuid4(),
            case_id=feedback.case_id,
            is_correct=feedback.is_correct,
            corrected_label=label.value if label is not None else None,
            moderator_id=moderator_id,
        )
        self.session.add(row)
        self.session.flush()
        return row

    def record(self, command: RecordFeedbackCommand) -> FeedbackRecord:
        event = FeedbackRecorded(
            command.case_id, command.is_correct, command.corrected_category
        )
        row = self._insert(event, None)
        return FeedbackRecord(row.public_id, row.created_at, command)

    def for_case(self, case_id: UUID) -> list[FeedbackRow]:
        query = select(FeedbackRow).where(FeedbackRow.case_id == case_id)
        return list(self.session.scalars(query.order_by(FeedbackRow.id)))


def feedback_uuid(row: FeedbackRow) -> UUID:
    return row.public_id
