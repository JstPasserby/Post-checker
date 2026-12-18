from datetime import datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from ml_lifecycle.domain.model_version import BUNDLE_PATTERN, ModelStage
from shared.contracts import load_contract


def _load_categories() -> list[str]:
    contract = load_contract("categories.v1.json")
    if not isinstance(contract, dict) or contract.get("version") != "categories.v1":
        raise ValueError("Expected a categories.v1 contract")
    categories = contract.get("categories")
    if (
        not isinstance(categories, list)
        or not categories
        or not all(isinstance(c, str) and c.isidentifier() for c in categories)
        or len(set(categories)) != len(categories)
    ):
        raise ValueError("Expected a non-empty list of unique category names")
    return categories


ViolationCategory = Enum(
    "ViolationCategory", {c: c for c in _load_categories()}, type=str
)


class Signal(BaseModel):
    model_config = ConfigDict(extra="forbid", protected_namespaces=())

    category: ViolationCategory
    score: float = Field(ge=0, le=1)
    model_version: str = Field(min_length=1)


class ImageRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    storage_key: str
    sha256: str


class AssessRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    image_ref: ImageRef
    caption: str
    bundle_version: str | None = None


class AssessResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", protected_namespaces=())

    assessment_id: str
    model_bundle_version: str = Field(pattern=BUNDLE_PATTERN)
    signals: list[Signal] = Field(min_length=1)
    produced_at: str = Field(
        pattern=(
            r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"
            r"(?:\.\d+)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$"
        ),
        json_schema_extra={"format": "date-time"},
    )
    latency_ms: int = Field(ge=0)


class RegistryModel(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)


class MetricsResponse(RegistryModel):
    f1_macro: float
    precision: float
    recall: float
    auc: float


class ModelVersionResponse(RegistryModel):
    version: str = Field(pattern=BUNDLE_PATTERN)
    stage: ModelStage
    artifact_path: str
    metrics: MetricsResponse
    registered_at: datetime
    promoted_at: datetime | None
    training_run_id: UUID | None


class ModelListResponse(RegistryModel):
    items: list[ModelVersionResponse]
    next_cursor: str | None


class PromoteRequest(RegistryModel):
    reason: str = Field(min_length=1, pattern=r"\S")


class PromoteResponse(RegistryModel):
    version: str
    stage: ModelStage
    promoted_at: datetime
    previous_champion: str | None


class ModelInfoResponse(RegistryModel):
    champion: ModelVersionResponse | None
    categories: list[str]
    degraded: bool
