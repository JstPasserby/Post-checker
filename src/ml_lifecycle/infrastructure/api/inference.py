"""Coordinate real-model startup, readiness and assessment for one ASGI lifespan."""

import logging
import os
from io import BytesIO
from pathlib import Path
from threading import Lock

from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError

from ml_lifecycle.domain.model_version import ModelVersion
from ml_lifecycle.infrastructure.inference.bundle import Bundle
from ml_lifecycle.infrastructure.persistence.db import get_session_factory
from ml_lifecycle.infrastructure.persistence.repositories import (
    SqlModelVersionRepository,
)
from shared.observability import ml

logger = logging.getLogger(__name__)
DEFAULT_MODELS = Path(__file__).resolve().parents[4] / "artifacts/bundles"
Target = tuple[Path, str]


def warmup_enabled():
    return os.getenv("ML_WARMUP", "1") == "1"


def _probe(bundle: Bundle):
    from PIL import Image

    sample = BytesIO()
    Image.new("RGB", (16, 16), "white").save(sample, format="PNG")
    bundle.assess(sample.getvalue(), "warm up")


class Inference:
    def __init__(self):
        self._lock = Lock()
        self._warmed: set[Target] = set()
        self._failed: set[Target] = set()

    def check_registry(self):
        if not os.getenv("DATABASE_URL") or os.getenv("USE_STUB") == "1":
            return
        try:
            factory = get_session_factory()
            with factory() as session:
                champion = SqlModelVersionRepository(session).champion()
        except SQLAlchemyError as exc:
            ml.event("registry_unavailable", "ERROR")
            raise HTTPException(503, "Model registry is unavailable.") from exc
        key = self.target(champion)
        if key:
            self.load(key)

    def target(self, champion: ModelVersion | None) -> Target | None:
        if champion is None or os.getenv("USE_STUB") == "1":
            return None
        root = Path(os.getenv("MODELS_DIR", DEFAULT_MODELS)).resolve()
        key = (root, champion.version)
        with self._lock:
            if key in self._failed:
                raise HTTPException(503, "Champion inference is unavailable.")
            # Preserve T8's logged directory-absent fallback in compatibility mode.
            if not (root / champion.version).is_dir() and not warmup_enabled():
                logger.warning(
                    "Missing bundle directory for %s, using stub", champion.version
                )
                return None
        return key

    def load(self, key: Target) -> Bundle:
        root, version = key
        with self._lock:
            if key in self._failed:
                raise HTTPException(503, "Champion inference is unavailable.")
            try:
                bundle = Bundle.load(version, root)
                if warmup_enabled() and key not in self._warmed:
                    _probe(bundle)
                    self._warmed.add(key)
                    ml.event("model_ready", version=version)
                return bundle
            except Exception as exc:
                self._failed.add(key)
                ml.increment("model_load_failures_total")
                ml.event("model_load_failed", "ERROR", version=version)
                raise HTTPException(503, "Champion inference is unavailable.") from exc
