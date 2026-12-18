import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx
import jsonschema
import pytest

from ml_lifecycle.infrastructure.api.schemas import (
    ViolationCategory as MLViolationCategory,
)
from moderation.domain.assessment import Assessment, Signal, ViolationCategory
from moderation.domain.errors import AssessmentContractError
from moderation.domain.model import Caption, ImageRef, Post
from moderation.infrastructure.ml_client.acl import AssessmentACL, MLServiceUnavailable

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "contracts/assess.v1.schema.json"
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
POST = Post(ImageRef("photos/42.jpg", "a" * 64), Caption("A caption"))


def fixture_payload(name="valid"):
    path = Path(__file__).parent / "fixtures" / f"assess_{name}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def assess_with(handler):
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return AssessmentACL(client).assess(POST)


def test_valid_contract_and_translation(monkeypatch):
    monkeypatch.delenv("ML_SERVICE_URL", raising=False)
    payload = fixture_payload()
    jsonschema.validate(payload, SCHEMA)

    def handler(request):
        assert request.method == "POST"
        assert str(request.url) == "http://ml-service:8001/v1/assess"
        assert json.loads(request.content) == {
            "image_ref": {"storage_key": "photos/42.jpg", "sha256": "a" * 64},
            "caption": "A caption",
        }
        return httpx.Response(200, json=payload)

    result = assess_with(handler)
    assert isinstance(result, Assessment)
    assert result.model_bundle_version == payload["model_bundle_version"]
    assert len(result.signals) == 4
    assert result.signals == tuple(
        Signal(
            ViolationCategory(item["category"]), item["score"], item["model_version"]
        )
        for item in payload["signals"]
    )
    assert result.produced_at.tzinfo is timezone.utc
    assert result.produced_at == datetime(
        2025, 1, 2, 3, 4, 5, 123456, tzinfo=timezone.utc
    )


@pytest.mark.parametrize(
    "name", ["bad_score", "unknown_category", "missing_bundle", "naive_produced_at"]
)
def test_invalid_fixtures_are_rejected(name):
    payload = fixture_payload(name)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(payload, SCHEMA)
    with pytest.raises(AssessmentContractError):
        assess_with(lambda request: httpx.Response(200, json=payload))


@pytest.mark.parametrize(
    "changes",
    [
        {"signals": []},
        {"model_bundle_version": "latest"},
        {"produced_at": "2025-02-30T12:00:00Z"},
        {"produced_at": "not a timestamp"},
        {"latency_ms": -1},
        {"unexpected": True},
    ],
)
def test_invalid_response_fields(changes):
    payload = fixture_payload() | changes
    with pytest.raises(AssessmentContractError):
        assess_with(lambda request: httpx.Response(200, json=payload))


@pytest.mark.parametrize(
    "changes", [{"score": -0.1}, {"model_version": ""}, {"extra": 1}]
)
def test_invalid_signal_fields(changes):
    payload = fixture_payload()
    payload["signals"][0].update(changes)
    with pytest.raises(AssessmentContractError):
        assess_with(lambda request: httpx.Response(200, json=payload))


@pytest.mark.parametrize(
    "timestamp", ["2025-01-02T06:04:05+03:00", "2025-01-01T23:04:05-04:00"]
)
def test_offset_normalized_to_utc_and_custom_service_url(monkeypatch, timestamp):
    monkeypatch.setenv("ML_SERVICE_URL", "http://custom.test:9000/")
    payload = fixture_payload() | {"produced_at": timestamp}

    def handler(request):
        assert str(request.url) == "http://custom.test:9000/v1/assess"
        return httpx.Response(200, json=payload)

    result = assess_with(handler)
    assert result.produced_at == datetime(2025, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    assert result.produced_at.tzinfo is timezone.utc


def test_non_json_response_is_a_contract_error():
    with pytest.raises(AssessmentContractError):
        assess_with(lambda request: httpx.Response(200, text="not JSON"))


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (400, AssessmentContractError),
        (422, AssessmentContractError),
        (503, MLServiceUnavailable),
        (504, MLServiceUnavailable),
    ],
)
def test_http_errors_are_translated(status, error):
    with pytest.raises(error):
        assess_with(lambda request: httpx.Response(status))


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ReadTimeout])
def test_transport_errors_are_translated(error):
    def handler(request):
        raise error("Unavailable", request=request)

    with pytest.raises(MLServiceUnavailable):
        assess_with(handler)


def test_ml_categories_match_domain():
    assert set(MLViolationCategory) == set(ViolationCategory)


def test_export_matches_committed_schema(tmp_path):
    output = tmp_path / "assess.v1.schema.json"
    subprocess.run(
        [sys.executable, ROOT / "scripts/export_schemas.py", "--output", output],
        check=True,
    )
    assert output.read_bytes() == SCHEMA_PATH.read_bytes()
