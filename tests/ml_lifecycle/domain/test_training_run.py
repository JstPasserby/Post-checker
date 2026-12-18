from datetime import timezone
from uuid import uuid4

import pytest

from ml_lifecycle.domain.errors import DomainError
from ml_lifecycle.domain.metrics import Metrics
from ml_lifecycle.domain.training_run import RunStatus, TrainingRun


def test_complete_running_run():
    run = TrainingRun(uuid4(), "data-1", {})
    assert run.status == RunStatus.PENDING
    metrics = Metrics(0.8, 0.82, 0.78, 0.85)
    with pytest.raises(DomainError):
        run.complete(metrics)
    run.start()
    assert run.status == RunStatus.RUNNING
    assert run.started_at.tzinfo is timezone.utc
    with pytest.raises(DomainError):
        run.start()
    run.complete(metrics)
    assert run.status == RunStatus.COMPLETED
    assert run.metrics == metrics
    assert run.finished_at >= run.started_at
    with pytest.raises(DomainError):
        run.fail("too late")


def test_failed_run_is_terminal():
    run = TrainingRun(uuid4(), "data-1", {})
    run.start()
    run.fail("bad dataset")
    assert run.status == RunStatus.FAILED
    assert run.failure_reason == "bad dataset"
    assert run.metrics is None and run.finished_at.tzinfo is timezone.utc
    with pytest.raises(DomainError):
        run.start()
