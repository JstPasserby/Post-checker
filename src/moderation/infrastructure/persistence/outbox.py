from sqlalchemy.orm import Session

from moderation.application.record_feedback import FeedbackRecord

from .models import OutboxRow


class SqlOutbox:
    def __init__(self, session: Session):
        self.session = session

    def enqueue(self, record: FeedbackRecord) -> None:
        correction = record.correction
        payload = {
            "feedback_id": str(record.feedback_id),
            "case_id": str(correction.case_id),
            "is_correct": correction.is_correct,
            "corrected_action": correction.corrected_action,
            "corrected_category": correction.corrected_category,
            "comment": correction.comment,
            "created_at": record.created_at.isoformat().replace("+00:00", "Z"),
        }
        self.session.add(OutboxRow(event_type="FeedbackRecorded", payload=payload))
        self.session.flush()
