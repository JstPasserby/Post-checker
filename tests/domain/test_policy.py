from datetime import datetime, timezone

import pytest

from moderation.domain.assessment import Assessment, Signal, ViolationCategory
from moderation.domain.decision import DecisionAction, Severity
from moderation.domain.errors import DomainError
from moderation.domain.policy import Policy, Rule


def assessment(*signals):
    return Assessment(signals, "bundle-v2", datetime.now(timezone.utc))


@pytest.fixture
def policy():
    return Policy(
        version="policy-v3",
        rules=(
            Rule(ViolationCategory.HARASSMENT, 0.4, 0.8, Severity.MEDIUM),
            Rule(ViolationCategory.VIOLENCE, 0.2, 0.6, Severity.HIGH),
        ),
    )


@pytest.mark.parametrize(
    ("score", "action"),
    [
        (0, DecisionAction.ALLOW),
        (0.39, DecisionAction.ALLOW),
        (0.4, DecisionAction.FLAG_FOR_REVIEW),
        (0.79, DecisionAction.FLAG_FOR_REVIEW),
        (0.8, DecisionAction.BLOCK),
        (1, DecisionAction.BLOCK),
    ],
)
def test_thresholds_are_inclusive(policy, score, action):
    signal = Signal(ViolationCategory.HARASSMENT, score, "text-v1")
    decision = policy.evaluate(assessment(signal))

    assert decision.action == action
    assert decision.severity == Severity.MEDIUM
    assert decision.policy_version == "policy-v3"
    assert decision.reason


def test_highest_score_wins_even_if_lower_score_would_block(policy):
    result = assessment(
        Signal(ViolationCategory.VIOLENCE, 0.65, "vision-v1"),
        Signal(ViolationCategory.HARASSMENT, 0.7, "text-v1"),
    )
    decision = policy.evaluate(result)

    assert decision.primary_category == ViolationCategory.HARASSMENT
    assert decision.action == DecisionAction.FLAG_FOR_REVIEW
    assert decision.severity == Severity.MEDIUM


def test_equal_scores_use_first_signal(policy):
    result = assessment(
        Signal(ViolationCategory.VIOLENCE, 0.7, "vision-v1"),
        Signal(ViolationCategory.HARASSMENT, 0.7, "text-v1"),
    )
    decision = policy.evaluate(result)

    assert decision.primary_category == ViolationCategory.VIOLENCE
    assert decision.action == DecisionAction.BLOCK
    assert decision.severity == Severity.HIGH


def test_block_takes_priority_when_thresholds_are_equal():
    rule = Rule(ViolationCategory.NSFW, 0.5, 0.5, Severity.HIGH)
    policy = Policy("policy-v1", (rule,))
    signal = Signal(ViolationCategory.NSFW, 0.5, "vision-v1")

    assert policy.evaluate(assessment(signal)).action == DecisionAction.BLOCK


def test_missing_rule_prevents_a_decision(policy):
    signal = Signal(ViolationCategory.HATE_SPEECH, 1, "text-v1")
    with pytest.raises(DomainError, match="hate_speech"):
        policy.evaluate(assessment(signal))


@pytest.mark.parametrize(("review", "block"), [(-0.1, 0.5), (0.6, 0.5), (0.5, 1.1)])
def test_invalid_thresholds_are_rejected(review, block):
    with pytest.raises(ValueError):
        Rule(ViolationCategory.NSFW, review, block, Severity.LOW)


def test_policy_preserves_rules_and_rejects_duplicate_categories():
    rule = Rule(ViolationCategory.NSFW, 0.3, 0.7, Severity.HIGH)
    rules = [rule]
    policy = Policy("policy-v1", rules)
    rules.append(rule)

    assert policy.rules == (rule,)
    with pytest.raises(ValueError, match="multiple rules"):
        Policy("policy-v2", rules)
