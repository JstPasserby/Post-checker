from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    JSON,
    BigInteger,
    ForeignKey,
    Integer,
    MetaData,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from shared.persistence import UTCDateTime, utc_now


class Base(DeclarativeBase):
    metadata = MetaData(schema="moderation")
    type_annotation_map = {datetime: UTCDateTime(), str: Text()}


# SQLite requires INTEGER PRIMARY KEY for automatic row IDs.
row_id = BigInteger().with_variant(Integer(), "sqlite")


class ModerationCaseRow(Base):
    __tablename__ = "moderation_case"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    image_key: Mapped[str]
    image_sha256: Mapped[str]
    caption: Mapped[str]
    status: Mapped[str]
    model_bundle_version: Mapped[str | None]
    assessment_produced_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    decided_at: Mapped[datetime | None]

    signals: Mapped[list[SignalRow]] = relationship(
        order_by="SignalRow.id", lazy="selectin", cascade="all, delete-orphan"
    )
    decision: Mapped[DecisionRow | None] = relationship(
        lazy="joined", cascade="all, delete-orphan"
    )


class SignalRow(Base):
    __tablename__ = "signal"

    id: Mapped[int] = mapped_column(row_id, primary_key=True)
    case_id: Mapped[UUID] = mapped_column(
        ForeignKey("moderation.moderation_case.id"), index=True
    )
    category: Mapped[str]
    score: Mapped[float]
    model_version: Mapped[str]


class DecisionRow(Base):
    __tablename__ = "decision"

    id: Mapped[int] = mapped_column(row_id, primary_key=True)
    case_id: Mapped[UUID] = mapped_column(
        ForeignKey("moderation.moderation_case.id"), unique=True
    )
    action: Mapped[str]
    primary_category: Mapped[str | None]
    severity: Mapped[str | None]
    reason: Mapped[str]
    policy_version: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class FeedbackRow(Base):
    __tablename__ = "feedback"

    id: Mapped[int] = mapped_column(row_id, primary_key=True)
    public_id: Mapped[UUID] = mapped_column(nullable=False, unique=True)
    case_id: Mapped[UUID] = mapped_column(ForeignKey("moderation.moderation_case.id"))
    is_correct: Mapped[bool]
    corrected_label: Mapped[str | None]
    moderator_id: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class OutboxRow(Base):
    __tablename__ = "outbox"

    id: Mapped[int] = mapped_column(row_id, primary_key=True)
    event_type: Mapped[str]
    payload: Mapped[dict] = mapped_column(JSONB().with_variant(JSON(), "sqlite"))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    published_at: Mapped[datetime | None]


class IdempotencyKeyRow(Base):
    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(primary_key=True)
    route: Mapped[str]
    request_hash: Mapped[str]
    response_status: Mapped[int | None]
    response_body: Mapped[dict | None] = mapped_column(
        JSONB(none_as_null=True).with_variant(JSON(none_as_null=True), "sqlite")
    )
    case_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("moderation.moderation_case.id")
    )
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
