import httpx
import pytest


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("path", "status"), [("/v1/health", "ok"), ("/v1/ready", "ready")]
)
async def test_service_status(app, path, status):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get(path)

    assert response.status_code == 200
    assert response.json() == {"status": status}
