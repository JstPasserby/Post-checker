import logging
import sys
from collections import defaultdict
from collections.abc import Callable

from moderation.domain.events import DomainEvent, ModerationDecided

logger = logging.getLogger("moderation.audit")
logger.setLevel(logging.INFO)
logger.propagate = False
if not logger.handlers:
    logger.addHandler(logging.StreamHandler(sys.stdout))


class InProcessEventBus:
    def __init__(self):
        self._handlers: dict[type, list[Callable]] = defaultdict(list)

    def subscribe(self, event_type: type, handler: Callable) -> None:
        self._handlers[event_type].append(handler)

    def publish(self, event: DomainEvent) -> None:
        for handler in self._handlers.get(type(event), ()):
            handler(event)


def log_decision(event: ModerationDecided) -> None:
    logger.info(
        "ModerationDecided case_id=%s action=%s policy_version=%s",
        event.case_id,
        event.decision.action.value,
        event.decision.policy_version,
    )
