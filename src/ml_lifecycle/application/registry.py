from collections.abc import Callable

from ml_lifecycle.domain.errors import DomainError
from ml_lifecycle.domain.model_version import ModelStage, ModelVersion
from ml_lifecycle.domain.ports import ModelVersionRepository


class ModelNotFound(Exception):
    pass


def _require_model(models: ModelVersionRepository, version: str) -> ModelVersion:
    model = models.get(version)
    if model is None:
        raise ModelNotFound(version)
    return model


def promote(
    models: ModelVersionRepository,
    version: str,
    smoke_test: Callable[[ModelVersion], None],
) -> tuple[ModelVersion, str | None]:
    target = _require_model(models, version)
    if target.stage != ModelStage.CANDIDATE:
        raise DomainError("Only a candidate can be promoted")
    smoke_test(target)
    previous = models.champion()
    for champion in models.list(stage=ModelStage.CHAMPION):
        champion.retire()
        models.save(champion)
    target.promote()
    models.save(target)
    return target, previous.version if previous else None


def retire(models: ModelVersionRepository, version: str) -> ModelVersion:
    target = _require_model(models, version)
    if target.stage != ModelStage.CHAMPION:
        raise DomainError("Only a champion can be retired")
    if len(models.list(stage=ModelStage.CHAMPION, limit=2)) < 2:
        raise DomainError("Promote a replacement before retiring the only champion")
    target.retire()
    models.save(target)
    return target
