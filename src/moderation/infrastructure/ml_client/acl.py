import os
from datetime import datetime, timezone

import httpx
from jsonschema import Draft202012Validator, ValidationError

from moderation.application.assess_post import ASSESSMENT_TIMEOUT
from moderation.application.errors import MLServiceUnavailable, MLTimeout
from moderation.domain.assessment import Assessment, Signal, ViolationCategory
from moderation.domain.errors import AssessmentContractError
from moderation.domain.model import Post
from moderation.domain.ports import AssessmentProvider
from shared.contracts import load_contract

_SCHEMA = load_contract("assess.v1.schema.json")
Draft202012Validator.check_schema(_SCHEMA)
_VALIDATOR = Draft202012Validator(_SCHEMA)


def _translate(response: httpx.Response) -> Assessment:
    try:
        payload = response.json()
        _VALIDATOR.validate(payload)
    except ValueError as exc:
        raise AssessmentContractError("Invalid JSON from ML service") from exc
    except ValidationError as exc:
        raise AssessmentContractError(
            f"Invalid assessment at {exc.json_path}: {exc.message}"
        ) from exc

    try:
        produced_at = datetime.fromisoformat(
            payload["produced_at"].replace("Z", "+00:00")
        )
        if produced_at.utcoffset() is None:
            raise ValueError("produced_at requires a timezone offset")
        produced_at = produced_at.astimezone(timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise AssessmentContractError("Invalid assessment produced_at") from exc

    signals = []
    for item in payload["signals"]:
        try:
            category = ViolationCategory(item["category"])
        except ValueError as exc:
            raise AssessmentContractError("Unknown violation category") from exc
        signals.append(Signal(category, item["score"], item["model_version"]))

    return Assessment(
        signals=tuple(signals),
        model_bundle_version=payload["model_bundle_version"],
        produced_at=produced_at,
    )


class AssessmentACL(AssessmentProvider):
    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client
        base_url = os.getenv("ML_SERVICE_URL", "http://ml-service:8001")
        self._url = f"{base_url.rstrip('/')}/v1/assess"

    def assess(self, post: Post) -> Assessment:
        body = {
            "image_ref": {
                "storage_key": post.image_ref.storage_key,
                "sha256": post.image_ref.sha256,
            },
            "caption": post.caption.text,
        }
        send = self._client.post if self._client is not None else httpx.post
        try:
            response = send(self._url, json=body, timeout=ASSESSMENT_TIMEOUT)
            if response.status_code == 504:
                raise MLTimeout("ML service timed out")
            if response.status_code in (400, 422):
                raise AssessmentContractError(
                    f"ML service rejected the request (HTTP {response.status_code})"
                )
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise MLTimeout("ML service timed out") from exc
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            raise MLServiceUnavailable("ML assessment request failed") from exc

        return _translate(response)
