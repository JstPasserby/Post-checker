"""Use a fresh in-memory SQLite database per test, with FK checks enabled.

An attached in-memory database named moderation preserves schema-qualified SQL.
The outbox uses SQLAlchemy's JSON variant on SQLite and JSONB on PostgreSQL.
"""

import pytest
from sqlalchemy import event

from moderation.infrastructure.persistence.db import (
    create_moderation_schema,
    get_engine,
)


@pytest.fixture
def engine(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    get_engine.cache_clear()
    engine = get_engine()

    @event.listens_for(engine, "connect")
    def configure_sqlite(connection, _):
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("ATTACH DATABASE ':memory:' AS moderation")

    try:
        create_moderation_schema(engine)
        yield engine
    finally:
        engine.dispose()
        get_engine.cache_clear()
