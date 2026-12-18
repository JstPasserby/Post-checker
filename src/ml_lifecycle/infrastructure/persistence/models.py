from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import JSON, Double, ForeignKey, MetaData, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from shared.persistence import UTCDateTime, utc_now


class Base(DeclarativeBase):
    metadata = MetaData(schema="ml_lifecycle")
    type_annotation_map = {
        str: Text(),
        datetime: UTCDateTime(),
        dict: JSONB(none_as_null=True).with_variant(JSON(none_as_null=True), "sqlite"),
    }


class FeedbackIngestRow(Base):
    __tablename__ = "feedback_ingest"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    feedback_id: Mapped[UUID] = mapped_column(unique=True)
    case_id: Mapped[UUID]
    payload: Mapped[dict]
    received_at: Mapped[datetime] = mapped_column(default=utc_now)


class TrainingRunRow(Base):
    __tablename__ = "training_run"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    dataset_version: Mapped[str]
    config: Mapped[dict]
    status: Mapped[str]
    metrics: Mapped[dict | None]
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]


class ModelVersionRow(Base):
    __tablename__ = "model_version"

    version: Mapped[str] = mapped_column(primary_key=True)
    training_run_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("ml_lifecycle.training_run.id")
    )
    artifact_path: Mapped[str]
    metrics: Mapped[dict]
    stage: Mapped[str]
    registered_at: Mapped[datetime] = mapped_column(default=utc_now)
    promoted_at: Mapped[datetime | None]


class DriftReportRow(Base):
    __tablename__ = "drift_report"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    metric_name: Mapped[str]
    value: Mapped[float] = mapped_column(Double)
    threshold: Mapped[float] = mapped_column(Double)
    recorded_at: Mapped[datetime] = mapped_column(default=utc_now)
