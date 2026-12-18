from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from .errors import AssessmentContractError


class ViolationCategory(str, Enum):
    HATE_SPEECH = "hate_speech"
    HARASSMENT = "harassment"
    NSFW = "nsfw"
    VIOLENCE = "violence"


@dataclass(frozen=True)
class Signal:
    category: ViolationCategory
    score: float
    model_version: str

    def __post_init__(self) -> None:
        try:
            category = ViolationCategory(self.category)
        except ValueError as exc:
            raise AssessmentContractError(
                f"Unknown category: {self.category!r}"
            ) from exc
        object.__setattr__(self, "category", category)
        if type(self.score) not in (int, float) or not 0 <= self.score <= 1:
            raise AssessmentContractError("Signal score must be a number in [0, 1]")
        if not isinstance(self.model_version, str) or not self.model_version.strip():
            raise AssessmentContractError("Signal requires a model version")


@dataclass(frozen=True)
class Assessment:
    signals: tuple[Signal, ...]
    model_bundle_version: str
    produced_at: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "signals", tuple(self.signals))
        if not self.signals:
            raise AssessmentContractError("Assessment requires at least one signal")
        if not all(isinstance(signal, Signal) for signal in self.signals):
            raise AssessmentContractError("Assessment requires validated signals")
        if (
            not isinstance(self.model_bundle_version, str)
            or not self.model_bundle_version.strip()
        ):
            raise AssessmentContractError("Assessment requires a model bundle version")
