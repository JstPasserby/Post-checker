import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter_ns
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request

from ml_lifecycle.domain.model_version import ModelVersion
from ml_lifecycle.infrastructure.inference import stub

from ..deps import current_champion
from ..inference import Inference
from ..schemas import AssessRequest, AssessResponse

router = APIRouter()
logger = logging.getLogger(__name__)


def _read_image(key: str) -> bytes:
    root = Path(os.getenv("UPLOADS_DIR", "uploads")).resolve()
    try:
        path = (root / key).resolve()
        if (
            Path(key).is_absolute()
            or not path.is_relative_to(root)
            or not path.is_file()
        ):
            raise HTTPException(400, "image not found")
        return path.read_bytes()
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(400, "image not found") from exc


def _signals(
    request: AssessRequest, champion: ModelVersion | None, inference: Inference
) -> list[dict]:
    if champion is None:
        logger.warning("No champion, using %s", stub.BUNDLE_VERSION)
    key = inference.target(champion)
    if key is None:
        return stub.assess(request.image_ref.sha256, request.caption)
    data = _read_image(request.image_ref.storage_key)
    bundle = inference.load(key)
    try:
        return bundle.assess(data, request.caption)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/v1/assess")
def assess(
    http: Request,
    request: AssessRequest,
    champion: ModelVersion | None = Depends(current_champion),
) -> AssessResponse:
    start = perf_counter_ns()
    signals = _signals(request, champion, http.app.state.inference)
    latency_ms = (perf_counter_ns() - start) // 1_000_000
    return AssessResponse(
        assessment_id=str(uuid4()),
        model_bundle_version=champion.version if champion else stub.BUNDLE_VERSION,
        signals=signals,
        produced_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        latency_ms=latency_ms,
    )
