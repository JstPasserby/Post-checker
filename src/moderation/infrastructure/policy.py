from pathlib import Path

from pydantic import BaseModel, ConfigDict, StrictFloat

from moderation.domain.assessment import ViolationCategory
from moderation.domain.decision import Severity
from moderation.domain.policy import Policy, Rule


class _RuleConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: ViolationCategory
    review_threshold: StrictFloat
    block_threshold: StrictFloat
    severity: Severity


class _PolicyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str
    rules: list[_RuleConfig]


class PolicyLoader:
    def __init__(self, path: Path):
        config = _PolicyConfig.model_validate_json(path.read_bytes())
        rules = tuple(Rule(**rule.model_dump()) for rule in config.rules)
        if {r.category for r in rules} != set(ViolationCategory):
            raise ValueError("Policy must cover every violation category")
        self._policy = Policy(config.version, rules)

    def load(self) -> Policy:
        return self._policy
