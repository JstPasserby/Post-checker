import logging
from datetime import datetime, timezone
from hashlib import sha256
from time import perf_counter_ns
from uuid import uuid4

from fastapi import APIRouter, Depends

from ml_lifecycle.domain.model_version import ModelVersion

from ..deps import current_champion
from ..schemas import AssessRequest, AssessResponse, Signal, ViolationCategory

router = APIRouter()
BUNDLE_VERSION = "bundle-2025-01-01-a"


def _score(request: AssessRequest, category: ViolationCategory) -> float:
    """Hash UTF-8(image SHA256 + caption + category) without separators.

    Divide the unsigned big-endian SHA-256 digest by 2**256 - 1 for a score in [0, 1].
    """
    text = request.image_ref.sha256 + request.caption + category.value
    digest = sha256(text.encode("utf-8")).digest()
    return int.from_bytes(digest, "big") / (2**256 - 1)


@router.post("/v1/assess")
async def assess(
    request: AssessRequest, champion: ModelVersion | None = Depends(current_champion)
) -> AssessResponse:
    if champion is None:
        logging.getLogger(__name__).warning("No champion, using %s", BUNDLE_VERSION)
    start = perf_counter_ns()
    signals = [
        Signal(
            category=category, score=_score(request, category), model_version="stub-v1"
        )
        for category in ViolationCategory
    ]
    latency_ms = (perf_counter_ns() - start) // 1_000_000
    return AssessResponse(
        assessment_id=str(uuid4()),
        model_bundle_version=champion.version if champion else BUNDLE_VERSION,
        signals=signals,
        produced_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        latency_ms=latency_ms,
    )
