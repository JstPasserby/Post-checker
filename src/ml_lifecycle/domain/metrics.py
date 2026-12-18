from dataclasses import dataclass

from .errors import DomainError


@dataclass(frozen=True)
class Metrics:
    f1_macro: float
    precision: float
    recall: float
    auc: float

    def __post_init__(self) -> None:
        for value in (self.f1_macro, self.precision, self.recall, self.auc):
            if type(value) not in (int, float) or not 0 <= value <= 1:
                raise DomainError("Metrics must be numbers in [0, 1]")
