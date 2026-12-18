from typing import Protocol
from uuid import UUID

from .assessment import Assessment
from .events import DomainEvent, FeedbackRecorded
from .model import ModerationCase, Post


class CaseRepository(Protocol):
    def save(self, case: ModerationCase) -> None: ...

    def get(self, case_id: UUID) -> ModerationCase | None: ...


class AssessmentProvider(Protocol):
    def assess(self, post: Post) -> Assessment: ...


class EventPublisher(Protocol):
    def publish(self, event: DomainEvent) -> None: ...


class FeedbackRepository(Protocol):
    def save(self, feedback: FeedbackRecorded) -> None: ...
