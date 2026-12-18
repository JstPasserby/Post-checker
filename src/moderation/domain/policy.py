from dataclasses import dataclass

from .assessment import Assessment, ViolationCategory
from .decision import Decision, DecisionAction, Severity
from .errors import DomainError


@dataclass(frozen=True)
class Rule:
    category: ViolationCategory
    review_threshold: float
    block_threshold: float
    severity: Severity

    def __post_init__(self) -> None:
        object.__setattr__(self, "category", ViolationCategory(self.category))
        object.__setattr__(self, "severity", Severity(self.severity))
        if not 0 <= self.review_threshold <= self.block_threshold <= 1:
            raise ValueError("Expected 0 <= review_threshold <= block_threshold <= 1")


@dataclass(frozen=True)
class Policy:
    version: str
    rules: tuple[Rule, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "rules", tuple(self.rules))
        if not self.version.strip():
            raise ValueError("Policy requires a version")
        if len({rule.category for rule in self.rules}) != len(self.rules):
            raise ValueError("Policy contains multiple rules for the same category")

    def evaluate(self, assessment: Assessment) -> Decision:
        """Use the first highest-scoring signal when scores tie."""
        primary = max(assessment.signals, key=lambda signal: signal.score)
        rule = next((r for r in self.rules if r.category == primary.category), None)
        if rule is None:
            raise DomainError(f"No rule for {primary.category.value} in {self.version}")

        score = primary.score
        if score >= rule.block_threshold:
            action = DecisionAction.BLOCK
            reason = f"Score {score} meets block threshold {rule.block_threshold}"
        elif score >= rule.review_threshold:
            action = DecisionAction.FLAG_FOR_REVIEW
            reason = f"Score {score} meets review threshold {rule.review_threshold}"
        else:
            action = DecisionAction.ALLOW
            reason = f"Score {score} is below review threshold {rule.review_threshold}"

        return Decision(
            action=action,
            primary_category=primary.category,
            severity=rule.severity,
            reason=reason,
            policy_version=self.version,
        )
