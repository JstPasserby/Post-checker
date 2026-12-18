from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from moderation.domain.errors import InvalidTransition
from moderation.domain.events import FeedbackRecorded
from moderation.domain.model import CaseStatus
from moderation.domain.ports import CaseRepository, EventPublisher

from .commands import RecordFeedbackCommand
from .errors import require_case


@dataclass(frozen=True)
class FeedbackRecord:
    feedback_id: UUID
    created_at: datetime
    correction: RecordFeedbackCommand


class FeedbackWriter(Protocol):
    def record(self, command: RecordFeedbackCommand) -> FeedbackRecord: ...


class Outbox(Protocol):
    def enqueue(self, record: FeedbackRecord) -> None: ...


def record_feedback(
    command: RecordFeedbackCommand,
    cases: CaseRepository,
    feedback: FeedbackWriter,
    outbox: Outbox,
    bus: EventPublisher,
) -> FeedbackRecord:
    case = require_case(cases, command.case_id)
    if case.status == CaseStatus.CLOSED:
        raise InvalidTransition("Closed cases cannot receive feedback")
    record = feedback.record(command)
    outbox.enqueue(record)
    bus.publish(
        FeedbackRecorded(case.id, command.is_correct, command.corrected_category)
    )
    return record
