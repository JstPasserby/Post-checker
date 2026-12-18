import pytest

from ml_lifecycle.domain.drift import (
    DriftReport,
    FeedbackRecord,
    compute_feedback_disagreement,
)


@pytest.mark.parametrize(
    "values, expected",
    [([], 0.0), ([True], 0.0), ([False], 1.0), ([False, True, True], 1 / 3)],
)
def test_disagreement(values, expected):
    assert (
        compute_feedback_disagreement([FeedbackRecord(v) for v in values]) == expected
    )


def test_breach_is_strict():
    assert not DriftReport("feedback_disagreement", 0.15, 0.15).breached
    assert DriftReport("feedback_disagreement", 0.16, 0.15).breached
