class DomainError(Exception):
    """A moderation domain invariant was violated."""


class InvalidTransition(DomainError):
    """The current case state does not permit the requested transition."""


class AssessmentContractError(DomainError, ValueError):
    """The assessment does not satisfy the moderation contract."""
