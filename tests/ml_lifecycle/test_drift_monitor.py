import json
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from string import ascii_lowercase
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from ml_lifecycle.domain.errors import DomainError
from ml_lifecycle.domain.model_version import ModelStage, ModelVersion
from ml_lifecycle.domain.training_run import RunStatus
from ml_lifecycle.infrastructure.persistence.db import create_ml_schema
from ml_lifecycle.infrastructure.persistence.models import (
    DriftReportRow,
    FeedbackIngestRow,
    ModelVersionRow,
    TrainingRunRow,
)
from ml_lifecycle.infrastructure.persistence.repositories import (
    SqlModelVersionRepository,
    SqlTrainingRunRepository,
)
from ml_lifecycle.infrastructure.worker import drift_monitor, trainer

NOW = datetime(2026, 2, 12, 10, tzinfo=timezone.utc)


@pytest.fixture
def session(ml_engine, monkeypatch):
    create_ml_schema(ml_engine)
    monkeypatch.setattr(trainer, "utc_now", lambda: NOW)
    with Session(ml_engine) as db:
        yield db


def seed(session, values):
    for index, correct in enumerate(values):
        session.add(
            FeedbackIngestRow(
                case_id=uuid4(),
                feedback_id=uuid4(),
                payload={"is_correct": correct},
                received_at=NOW + timedelta(seconds=index),
            )
        )
    session.commit()


@pytest.mark.parametrize("values", [[], [False, False, True, True]])
def test_below_threshold_uses_latest_window(session, values):
    seed(session, values)
    result = drift_monitor.run_once(session, window=2)
    assert not result["breached"] and result["sample_size"] == min(len(values), 2)
    report = session.scalars(select(DriftReportRow)).one()
    assert report.metric_name == "feedback_disagreement"
    assert report.value == 0 and report.threshold == 0.15
    assert report.recorded_at.tzinfo is timezone.utc
    assert session.scalar(select(TrainingRunRow)) is None
    assert session.scalar(select(ModelVersionRow)) is None


def test_breach_trains_and_registers_next_available_version(session):
    seed(session, [True, False])
    for letter in "ab":
        result = drift_monitor.run_once(session)
        assert result["breached"] and result["value"] == 0.5
        version = f"bundle-2026-02-12-{letter}"
        assert result["candidate"] == version
        run = SqlTrainingRunRepository(session).get(UUID(result["training_run_id"]))
        assert run.status == RunStatus.COMPLETED
        assert run.finished_at >= run.started_at
        assert run.metrics == trainer.stub_metrics(run.id)
        assert 0.70 <= run.metrics.f1_macro <= 0.90
        model = SqlModelVersionRepository(session).get(version)
        assert model.stage == ModelStage.CANDIDATE
        assert model.metrics == run.metrics
        assert model.training_run_id == run.id
        assert model.artifact_path == f"s3://stub/{version}"
        assert model.registered_at == NOW and model.promoted_at is None
    assert len(session.scalars(select(DriftReportRow)).all()) == 2


def test_cli_reads_environment(session, monkeypatch, capsys):
    seed(session, [True, False])
    monkeypatch.setenv("DRIFT_WINDOW", "1")
    monkeypatch.setenv("DRIFT_THRESHOLD", "0.9")
    drift_monitor.main()
    result = json.loads(capsys.readouterr().out)
    assert result["threshold"] == 0.9 and result["sample_size"] == 1
    assert result["candidate"] == "bundle-2026-02-12-a"


def test_daily_capacity_records_failure_without_overwriting(session):
    seed(session, [False])
    for letter in ascii_lowercase:
        session.add(
            ModelVersionRow(
                version=f"bundle-2026-02-12-{letter}",
                artifact_path="s3://stub",
                metrics=asdict(trainer.stub_metrics(uuid4())),
                stage="CANDIDATE",
            )
        )
    session.commit()
    with pytest.raises(DomainError, match="26"):
        drift_monitor.run_once(session)
    assert len(session.scalars(select(ModelVersionRow)).all()) == 26
    run = session.scalars(select(TrainingRunRow)).one()
    assert run.status == "FAILED" and run.metrics is None
    assert session.scalars(select(DriftReportRow)).one().value == 1


def test_smoke_checks_version_metrics_and_categories(monkeypatch):
    model = ModelVersion(
        "bundle-2026-02-12-a", None, "stub", trainer.stub_metrics(uuid4())
    )
    trainer.run_smoke_tests(model)
    model.version = "latest"
    with pytest.raises(DomainError):
        trainer.run_smoke_tests(model)
    model.version = "bundle-2026-02-12-a"
    metrics = model.metrics
    model.metrics = None
    with pytest.raises(DomainError):
        trainer.run_smoke_tests(model)
    model.metrics = metrics
    load = trainer.load_contract
    monkeypatch.setattr(
        trainer,
        "load_contract",
        lambda name: (
            {"version": "categories.v1", "categories": ["violence"]}
            if name == "categories.v1.json"
            else load(name)
        ),
    )
    with pytest.raises(DomainError, match="categories"):
        trainer.run_smoke_tests(model)
