from collections import defaultdict
from collections.abc import Callable

from moderation.domain.events import DomainEvent, ModerationDecided
from shared.observability import moderation


class InProcessEventBus:
    def __init__(self):
        self._handlers: dict[type, list[Callable]] = defaultdict(list)

    def subscribe(self, event_type: type, handler: Callable) -> None:
        self._handlers[event_type].append(handler)

    def publish(self, event: DomainEvent) -> None:
        for handler in self._handlers.get(type(event), ()):
            handler(event)


def log_decision(event: ModerationDecided) -> None:
    action = event.decision.action.value
    moderation.increment("decisions_total", action=action)
    moderation.event(
        "ModerationDecided", action=action, policy=event.decision.policy_version
    )
