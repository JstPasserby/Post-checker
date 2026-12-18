from dataclasses import replace
from datetime import datetime, timezone

import pytest

from moderation.domain.assessment import Assessment, Signal, ViolationCategory
from moderation.domain.decision import DecisionAction, Severity
from moderation.domain.errors import (
    AssessmentContractError,
    DomainError,
    InvalidTransition,
)
from moderation.domain.model import Caption, CaseStatus, ImageRef, ModerationCase, Post
from moderation.domain.policy import Policy, Rule


@pytest.fixture
def case():
    post = Post(ImageRef("images/post.png", "a" * 64), Caption("A caption"))
    return ModerationCase.submit(post)


@pytest.fixture
def policy():
    rule = Rule(ViolationCategory.VIOLENCE, 0.4, 0.8, Severity.HIGH)
    return Policy("policy-v1", (rule,))


def assessment(score):
    signal = Signal(ViolationCategory.VIOLENCE, score, "vision-v2")
    return Assessment((signal,), "bundle-v3", datetime.now(timezone.utc))


def test_submission_through_closure(case, policy):
    assert case.status == CaseStatus.PENDING
    assert case.assessment is None
    assert case.decision is None

    result = assessment(0.1)
    case.attach_assessment(result)
    assert case.status == CaseStatus.ASSESSED
    assert case.assessment == result

    decision = case.decide(policy)
    assert case.status == CaseStatus.DECIDED
    assert case.decision == decision
    assert decision.action == DecisionAction.ALLOW

    case.close()
    assert case.status == CaseStatus.CLOSED
    with pytest.raises(InvalidTransition):
        case.attach_assessment(assessment(0.9))
    assert case.assessment == result


def test_pending_case_cannot_skip_assessment(case, policy):
    with pytest.raises(InvalidTransition):
        case.decide(policy)
    with pytest.raises(InvalidTransition):
        case.close()
    assert case.status == CaseStatus.PENDING
    assert case.decision is None


def test_failed_assessment_requires_retry(case):
    with pytest.raises(AssessmentContractError):
        case.attach_assessment(None)
    assert case.status == CaseStatus.PENDING
    case.fail_assessment()
    assert case.status == CaseStatus.FAILED_ASSESSMENT
    with pytest.raises(InvalidTransition):
        case.attach_assessment(assessment(0.5))
    case.retry()
    assert case.status == CaseStatus.PENDING
    case.attach_assessment(assessment(0.5))
    assert case.status == CaseStatus.ASSESSED


def test_evaluation_error_leaves_case_assessed(case):
    case.attach_assessment(assessment(0.5))
    with pytest.raises(DomainError, match="No rule"):
        case.decide(Policy("incomplete", ()))
    assert case.status == CaseStatus.ASSESSED
    assert case.decision is None


def test_flagged_case_requires_review_before_override(case, policy):
    case.attach_assessment(assessment(0.5))
    original = case.decide(policy)
    correction = replace(original, action=DecisionAction.ALLOW)
    reason = "Moderator confirmed the scene was staged"

    with pytest.raises(InvalidTransition):
        case.override(correction, reason)
    with pytest.raises(InvalidTransition):
        case.close()
    assert case.decision == original

    case.start_review()
    assert case.status == CaseStatus.UNDER_REVIEW
    case.override(correction, reason)
    assert case.status == CaseStatus.DECIDED
    assert case.decision == replace(correction, reason=reason)
    case.close()
    assert case.status == CaseStatus.CLOSED


def test_moderator_can_confirm_and_close(case, policy):
    case.attach_assessment(assessment(0.5))
    decision = case.decide(policy)
    case.start_review()
    case.close()
    assert case.status == CaseStatus.CLOSED
    assert case.decision == decision


@pytest.mark.parametrize("appealed", [True, False])
def test_blocked_case_can_close_with_or_without_appeal(case, policy, appealed):
    case.attach_assessment(assessment(0.9))
    case.decide(policy)
    if appealed:
        case.appeal()
        assert case.status == CaseStatus.APPEALED
    case.close()
    assert case.status == CaseStatus.CLOSED


def test_allowed_case_cannot_enter_review_or_appeal(case, policy):
    case.attach_assessment(assessment(0.1))
    case.decide(policy)
    with pytest.raises(InvalidTransition):
        case.start_review()
    with pytest.raises(InvalidTransition):
        case.appeal()
    assert case.status == CaseStatus.DECIDED
