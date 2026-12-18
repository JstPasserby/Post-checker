import os

import httpx
import pytest


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("path", "status"), [("/v1/health", "ok"), ("/v1/ready", "ready")]
)
async def test_service_status(app, path, status, monkeypatch):
    # ASGITransport does not run database setup. PostgreSQL startup is tested below.
    monkeypatch.delenv("DATABASE_URL", raising=False)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get(path)

    assert response.status_code == 200
    assert response.json() == {"status": status}


@pytest.mark.skipif(
    not os.getenv("DATABASE_URL", "").startswith("postgresql"),
    reason="Requires a PostgreSQL test database",
)
def test_postgres_services_start_and_read_their_schemas(monkeypatch):
    from fastapi.testclient import TestClient

    from ml_lifecycle.infrastructure.api.main import app as ml
    from moderation.infrastructure.api.main import app as moderation

    monkeypatch.setenv("API_KEYS", "ci-reader:user")
    headers = {"Authorization": "Bearer ci-reader"}
    with TestClient(moderation) as api, TestClient(ml) as models:
        for client, path in [(api, "/v1/cases"), (models, "/v1/models")]:
            response = client.get(path, headers=headers)
            assert response.status_code == 200, response.text
            assert isinstance(response.json()["items"], list)
