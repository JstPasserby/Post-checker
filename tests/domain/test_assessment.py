import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from moderation.domain.assessment import Assessment, Signal, ViolationCategory
from moderation.domain.errors import AssessmentContractError


def test_categories_match_shared_contract():
    path = Path(__file__).resolve().parents[2] / "contracts/categories.v1.json"
    contract = json.loads(path.read_text(encoding="utf-8"))
    assert {category.value for category in ViolationCategory} == set(
        contract["categories"]
    )


@pytest.mark.parametrize(
    "score", [-0.01, 1.01, float("nan"), float("inf"), True, "0.5"]
)
def test_rejects_invalid_score(score):
    with pytest.raises(AssessmentContractError, match="score"):
        Signal(ViolationCategory.VIOLENCE, score, "vision-v1")


def test_rejects_unknown_category():
    with pytest.raises(AssessmentContractError, match="category"):
        Signal("unknown", 0.7, "vision-v1")


def test_rejects_empty_assessment():
    with pytest.raises(AssessmentContractError, match="at least one signal"):
        Assessment((), "bundle-v1", datetime.now(timezone.utc))


def test_rejects_unvalidated_signals():
    with pytest.raises(AssessmentContractError, match="validated signals"):
        Assessment(({"score": 0.5},), "bundle-v1", datetime.now(timezone.utc))


def test_signal_and_bundle_versions_are_required():
    with pytest.raises(AssessmentContractError, match="model version"):
        Signal(ViolationCategory.HARASSMENT, 0.2, "")
    signal = Signal(ViolationCategory.HARASSMENT, 0.2, "text-v3")
    with pytest.raises(AssessmentContractError, match="bundle version"):
        Assessment((signal,), " ", datetime.now(timezone.utc))


def test_assessment_keeps_original_signals_and_versions():
    signals = [Signal(ViolationCategory.HARASSMENT, 0.2, "text-v3")]
    assessment = Assessment(signals, "bundle-v7", datetime.now(timezone.utc))
    signals.clear()

    assert assessment.model_bundle_version == "bundle-v7"
    assert assessment.signals[0].model_version == "text-v3"
