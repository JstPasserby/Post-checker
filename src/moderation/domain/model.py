from dataclasses import dataclass, replace
from enum import Enum
from uuid import UUID, uuid4

from .assessment import Assessment
from .decision import Decision, DecisionAction
from .errors import AssessmentContractError, InvalidTransition
from .policy import Policy


@dataclass(frozen=True)
class Caption:
    text: str


@dataclass(frozen=True)
class ImageRef:
    storage_key: str
    sha256: str


@dataclass(frozen=True)
class Post:
    image_ref: ImageRef
    caption: Caption


class CaseStatus(str, Enum):
    PENDING = "PENDING"
    ASSESSED = "ASSESSED"
    DECIDED = "DECIDED"
    UNDER_REVIEW = "UNDER_REVIEW"
    APPEALED = "APPEALED"
    CLOSED = "CLOSED"
    FAILED_ASSESSMENT = "FAILED_ASSESSMENT"


class ModerationCase:
    def __init__(self, case_id: UUID, post: Post) -> None:
        self._id = case_id
        self._post = post
        self._status = CaseStatus.PENDING
        self._assessment: Assessment | None = None
        self._decision: Decision | None = None

    @classmethod
    def submit(cls, post: Post, case_id: UUID | None = None) -> "ModerationCase":
        return cls(case_id or uuid4(), post)

    @property
    def id(self) -> UUID:
        return self._id

    @property
    def post(self) -> Post:
        return self._post

    @property
    def status(self) -> CaseStatus:
        return self._status

    @property
    def assessment(self) -> Assessment | None:
        return self._assessment

    @property
    def decision(self) -> Decision | None:
        return self._decision

    def _require_status(self, *allowed: CaseStatus) -> None:
        if self._status not in allowed:
            expected = ", ".join(status.value for status in allowed)
            raise InvalidTransition(f"Expected {expected}, got {self._status.value}")

    def attach_assessment(self, assessment: Assessment) -> None:
        self._require_status(CaseStatus.PENDING)
        if not isinstance(assessment, Assessment):
            raise AssessmentContractError("Expected a validated Assessment")
        self._assessment = assessment
        self._status = CaseStatus.ASSESSED

    def fail_assessment(self) -> None:
        self._require_status(CaseStatus.PENDING)
        self._status = CaseStatus.FAILED_ASSESSMENT

    def retry(self) -> None:
        self._require_status(CaseStatus.FAILED_ASSESSMENT)
        self._status = CaseStatus.PENDING

    def decide(self, policy: Policy) -> Decision:
        self._require_status(CaseStatus.ASSESSED)
        assert self._assessment is not None
        self._decision = policy.evaluate(self._assessment)
        self._status = CaseStatus.DECIDED
        return self._decision

    def _require_action(self, *allowed: DecisionAction) -> None:
        self._require_status(CaseStatus.DECIDED)
        if self._decision is None or self._decision.action not in allowed:
            expected = ", ".join(action.value for action in allowed)
            raise InvalidTransition(f"Expected a decision of {expected}")

    def start_review(self) -> None:
        self._require_action(DecisionAction.FLAG_FOR_REVIEW)
        self._status = CaseStatus.UNDER_REVIEW

    def appeal(self) -> None:
        self._require_action(DecisionAction.BLOCK)
        self._status = CaseStatus.APPEALED

    def override(self, decision: Decision, reason: str) -> None:
        self._require_status(CaseStatus.UNDER_REVIEW)
        self._decision = replace(decision, reason=reason)
        self._status = CaseStatus.DECIDED

    def close(self) -> None:
        if self._status == CaseStatus.DECIDED:
            self._require_action(DecisionAction.ALLOW, DecisionAction.BLOCK)
        else:
            self._require_status(CaseStatus.UNDER_REVIEW, CaseStatus.APPEALED)
        self._status = CaseStatus.CLOSED
