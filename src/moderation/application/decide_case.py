from typing import Protocol

from moderation.domain.events import ModerationDecided
from moderation.domain.model import ModerationCase
from moderation.domain.policy import Policy
from moderation.domain.ports import CaseRepository, EventPublisher

from .commands import DecideCaseCommand
from .errors import require_case


class PolicyLoader(Protocol):
    def load(self) -> Policy: ...


def decide_case(
    command: DecideCaseCommand,
    cases: CaseRepository,
    policies: PolicyLoader,
    bus: EventPublisher,
) -> ModerationCase:
    case = require_case(cases, command.case_id)
    decision = case.decide(policies.load())
    cases.save(case)
    bus.publish(ModerationDecided(case.id, decision))
    return case
