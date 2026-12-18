import json
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

import httpx
import jsonschema
import pytest
import pytest_asyncio

from ml_lifecycle.infrastructure.api.main import app

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"
BODY = {
    "image_ref": {"storage_key": "photos/example.jpg", "sha256": "b" * 64},
    "caption": "Café at sunset",
}


@pytest_asyncio.fixture
async def client(monkeypatch):
    # These tests exercise the fallback bundle without a registry.
    monkeypatch.delenv("DATABASE_URL", raising=False)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.mark.asyncio
async def test_assess_produces_deterministic_signals(client):
    schema = json.loads((CONTRACTS / "assess.v1.schema.json").read_text())
    categories = json.loads((CONTRACTS / "categories.v1.json").read_text())[
        "categories"
    ]
    first = await client.post("/v1/assess", json=BODY)
    second = await client.post("/v1/assess", json=BODY)
    assert first.status_code == second.status_code == 200
    result = first.json()
    jsonschema.validate(result, schema)
    assert result["model_bundle_version"] == "bundle-2025-01-01-a"
    assert result["signals"] == second.json()["signals"]
    assert [signal["category"] for signal in result["signals"]] == categories
    for signal in result["signals"]:
        text = BODY["image_ref"]["sha256"] + BODY["caption"] + signal["category"]
        expected = int(sha256(text.encode()).hexdigest(), 16) / (2**256 - 1)
        assert signal["score"] == expected
    assert result["produced_at"].endswith("Z")
    produced = datetime.fromisoformat(result["produced_at"].replace("Z", "+00:00"))
    assert produced.tzinfo is timezone.utc


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"caption": "Missing image"},
        {**BODY, "extra": 1},
        {**BODY, "image_ref": {**BODY["image_ref"], "extra": 1}},
        {**BODY, "image_ref": {"storage_key": "missing-hash.jpg"}},
    ],
)
async def test_invalid_assess_request_returns_422(client, body):
    response = await client.post("/v1/assess", json=body)
    assert response.status_code == 422
