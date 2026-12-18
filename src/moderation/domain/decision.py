from dataclasses import dataclass
from enum import Enum

from .assessment import ViolationCategory


class DecisionAction(str, Enum):
    ALLOW = "ALLOW"
    FLAG_FOR_REVIEW = "FLAG_FOR_REVIEW"
    BLOCK = "BLOCK"


class Severity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


@dataclass(frozen=True)
class Decision:
    action: DecisionAction
    primary_category: ViolationCategory
    severity: Severity
    reason: str
    policy_version: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "action", DecisionAction(self.action))
        object.__setattr__(
            self, "primary_category", ViolationCategory(self.primary_category)
        )
        object.__setattr__(self, "severity", Severity(self.severity))
