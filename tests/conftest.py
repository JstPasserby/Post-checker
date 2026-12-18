import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from ml_lifecycle.infrastructure.api.main import app as ml_app
from ml_lifecycle.infrastructure.persistence import db as ml_db
from moderation.infrastructure.api.main import app as moderation_app


@pytest.fixture(params=[moderation_app, ml_app], ids=["moderation-api", "ml-service"])
def app(request):
    return request.param


@pytest.fixture
def feedback_batch():
    path = Path(__file__).parent / "contracts/fixtures/feedback_export_valid.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def ml_engine(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'main.sqlite'}")
    ml_db.get_engine.cache_clear()
    engine = ml_db.get_engine()

    @event.listens_for(engine, "connect")
    def attach(connection, _):
        connection.execute(
            "ATTACH DATABASE ? AS ml_lifecycle", (str(tmp_path / "ml.sqlite"),)
        )

    try:
        yield engine
    finally:
        engine.dispose()
        ml_db.get_engine.cache_clear()


@pytest.fixture
def ingest_client(monkeypatch, ml_engine):
    monkeypatch.setenv("API_KEYS", "publisher:service,client:user,reviewer:moderator")
    with TestClient(ml_app) as client:
        yield client
