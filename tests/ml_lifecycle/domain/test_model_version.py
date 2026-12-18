from datetime import timezone
from uuid import uuid4

import pytest

from ml_lifecycle.domain.errors import DomainError
from ml_lifecycle.domain.metrics import Metrics
from ml_lifecycle.domain.model_version import ModelStage, ModelVersion

METRICS = Metrics(0.8, 0.82, 0.78, 0.85)


@pytest.fixture
def candidate():
    return ModelVersion("bundle-2026-04-01-a", uuid4(), "s3://stub/test", METRICS)


def test_promote_then_retire(candidate):
    assert candidate.stage == ModelStage.CANDIDATE
    assert candidate.promoted_at is None
    candidate.promote()
    assert candidate.stage == ModelStage.CHAMPION
    assert candidate.promoted_at.tzinfo is timezone.utc
    candidate.retire()
    assert candidate.stage == ModelStage.RETIRED
    with pytest.raises(DomainError):
        candidate.promote()


def test_reject_is_terminal(candidate):
    candidate.reject("smoke check failed")
    assert candidate.stage == ModelStage.REJECTED
    assert candidate.rejection_reason == "smoke check failed"
    with pytest.raises(DomainError):
        candidate.promote()
    with pytest.raises(DomainError):
        candidate.retire()


def test_invalid_transitions_leave_stage_unchanged(candidate):
    with pytest.raises(DomainError):
        candidate.retire()
    candidate.promote()
    with pytest.raises(DomainError):
        candidate.promote()
    with pytest.raises(DomainError):
        candidate.reject("too late")
    assert candidate.stage == ModelStage.CHAMPION


@pytest.mark.parametrize(
    "version", ["latest", "bundle-2026-04-01-aa", "bundle-2026-4-1-A"]
)
def test_version_pattern(version):
    with pytest.raises(DomainError):
        ModelVersion(version, uuid4(), "s3://stub/test", METRICS)
