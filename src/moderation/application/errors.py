from uuid import UUID

from moderation.domain.model import ModerationCase
from moderation.domain.ports import CaseRepository


class NotFound(Exception):
    """The requested moderation case does not exist."""


class MLServiceUnavailable(Exception):
    """The provider could not complete the assessment."""


class MLTimeout(MLServiceUnavailable):
    """The assessment exceeded its time budget."""


def require_case(cases: CaseRepository, case_id: UUID) -> ModerationCase:
    case = cases.get(case_id)
    if case is None:
        raise NotFound(f"Case {case_id} was not found")
    return case
