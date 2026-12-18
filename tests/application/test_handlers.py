from dataclasses import replace
from datetime import datetime, timezone
from threading import Event
from uuid import uuid4

import pytest

from moderation.application.assess_post import assess_post
from moderation.application.commands import (
    AssessPostCommand,
    DecideCaseCommand,
    RecordFeedbackCommand,
    SubmitPostCommand,
)
from moderation.application.decide_case import decide_case
from moderation.application.errors import MLServiceUnavailable, MLTimeout, NotFound
from moderation.application.record_feedback import FeedbackRecord, record_feedback
from moderation.application.submit_post import submit_post
from moderation.domain.assessment import Assessment, Signal, ViolationCategory
from moderation.domain.decision import DecisionAction, Severity
from moderation.domain.errors import (
    AssessmentContractError,
    DomainError,
    InvalidTransition,
)
from moderation.domain.events import (
    AssessmentCompleted,
    FeedbackRecorded,
    ModerationDecided,
    PostSubmitted,
)
from moderation.domain.model import CaseStatus, ImageRef
from moderation.domain.policy import Policy, Rule

SUBMIT = SubmitPostCommand(ImageRef("photos/image", "a" * 64), "Caption")
CATEGORY = ViolationCategory.HARASSMENT


class Cases:
    def __init__(self):
        self.rows = {}
        self.statuses = []

    def save(self, case):
        self.rows[case.id] = case
        self.statuses.append(case.status)

    def get(self, case_id):
        return self.rows.get(case_id)


class Bus:
    def __init__(self):
        self.events = []

    def publish(self, event):
        self.events.append(event)


class Provider:
    def assess(self, post):
        assert post.caption.text == SUBMIT.caption
        return Assessment(
            (Signal(CATEGORY, 0.9, "text-v2"),), "bundle-v3", datetime.now(timezone.utc)
        )


class Policies:
    def load(self):
        return Policy("rules-v1", (Rule(CATEGORY, 0.4, 0.8, Severity.HIGH),))


class Feedback:
    def __init__(self):
        self.records = []

    def record(self, command):
        row = FeedbackRecord(uuid4(), datetime.now(timezone.utc), command)
        self.records.append(row)
        return row


class Outbox:
    def __init__(self):
        self.rows = []

    def enqueue(self, record):
        self.rows.append(record)


def test_submit_assess_decide_and_record_feedback():
    cases, bus = Cases(), Bus()
    case = submit_post(SUBMIT, cases, bus)
    assert case.status == CaseStatus.PENDING
    assert case.post.image_ref == SUBMIT.image_ref
    assessed = assess_post(AssessPostCommand(case.id), cases, Provider(), bus)
    assert assessed.assessment.model_bundle_version == "bundle-v3"
    decided = decide_case(DecideCaseCommand(case.id), cases, Policies(), bus)
    assert decided.decision.action == DecisionAction.BLOCK
    assert cases.statuses == [
        CaseStatus.PENDING,
        CaseStatus.ASSESSED,
        CaseStatus.DECIDED,
    ]
    feedback, outbox = Feedback(), Outbox()
    command = RecordFeedbackCommand(
        case.id, False, DecisionAction.ALLOW, CATEGORY, "reviewed"
    )
    record = record_feedback(command, cases, feedback, outbox, bus)
    assert feedback.records == outbox.rows == [record]
    assert record.correction == command
    assert bus.events == [
        PostSubmitted(case.id),
        AssessmentCompleted(case.id, "bundle-v3"),
        ModerationDecided(case.id, decided.decision),
        FeedbackRecorded(case.id, False, CATEGORY),
    ]


@pytest.mark.parametrize(
    "command",
    [
        replace(SUBMIT, caption="  "),
        replace(SUBMIT, image_ref=ImageRef("", "a" * 64)),
        replace(SUBMIT, image_ref=ImageRef("key", "bad-digest")),
    ],
)
def test_invalid_submission_has_no_side_effects(command):
    cases, bus = Cases(), Bus()
    with pytest.raises(DomainError):
        submit_post(command, cases, bus)
    assert not cases.rows and not bus.events


@pytest.mark.parametrize(
    "error", [AssessmentContractError, MLServiceUnavailable, MLTimeout]
)
def test_provider_failure_saves_failed_case(error):
    class FailingProvider:
        def assess(self, post):
            raise error()

    cases, bus = Cases(), Bus()
    case = submit_post(SUBMIT, cases, bus)
    with pytest.raises(error):
        assess_post(AssessPostCommand(case.id), cases, FailingProvider(), bus)
    assert cases.statuses == [CaseStatus.PENDING, CaseStatus.FAILED_ASSESSMENT]
    assert bus.events == [PostSubmitted(case.id)]


def test_reassessment_reuses_failed_case_without_resubmitting():
    cases, bus = Cases(), Bus()
    case = submit_post(SUBMIT, cases, bus)
    case.fail_assessment()
    cases.save(case)

    result = assess_post(AssessPostCommand(case.id), cases, Provider(), bus)
    assert result.id == case.id
    assert cases.statuses[-2:] == [CaseStatus.PENDING, CaseStatus.ASSESSED]
    assert bus.events == [
        PostSubmitted(case.id),
        AssessmentCompleted(case.id, "bundle-v3"),
    ]


def test_assessment_wall_clock_budget(monkeypatch):
    release = Event()

    class SlowProvider(Provider):
        def assess(self, post):
            release.wait(1)
            return super().assess(post)

    monkeypatch.setattr("moderation.application.assess_post.ASSESSMENT_TIMEOUT", 0.01)
    cases, bus = Cases(), Bus()
    case = submit_post(SUBMIT, cases, bus)
    try:
        with pytest.raises(MLTimeout):
            assess_post(AssessPostCommand(case.id), cases, SlowProvider(), bus)
    finally:
        release.set()
    assert cases.statuses[-1] == CaseStatus.FAILED_ASSESSMENT


def test_unknown_case_rejected_before_any_writes():
    cases, bus, feedback, outbox = Cases(), Bus(), Feedback(), Outbox()
    missing = uuid4()
    with pytest.raises(NotFound):
        assess_post(AssessPostCommand(missing), cases, Provider(), bus)
    with pytest.raises(NotFound):
        decide_case(DecideCaseCommand(missing), cases, Policies(), bus)
    with pytest.raises(NotFound):
        record_feedback(
            RecordFeedbackCommand(missing, True), cases, feedback, outbox, bus
        )
    assert not (cases.rows or feedback.records or outbox.rows or bus.events)


def test_invalid_transitions_and_closed_feedback():
    cases, bus = Cases(), Bus()
    case = submit_post(SUBMIT, cases, bus)
    with pytest.raises(InvalidTransition):
        decide_case(DecideCaseCommand(case.id), cases, Policies(), bus)
    assess_post(AssessPostCommand(case.id), cases, Provider(), bus)
    with pytest.raises(InvalidTransition):
        assess_post(AssessPostCommand(case.id), cases, Provider(), bus)
    decide_case(DecideCaseCommand(case.id), cases, Policies(), bus)
    case.close()
    feedback, outbox = Feedback(), Outbox()
    with pytest.raises(InvalidTransition):
        record_feedback(
            RecordFeedbackCommand(case.id, True), cases, feedback, outbox, bus
        )
    assert not feedback.records and not outbox.rows
    assert len(bus.events) == 3
