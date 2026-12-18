import os
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.schema import CreateSchema

from .models import Base


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    url = make_url(os.environ["DATABASE_URL"])
    if url.drivername == "postgresql":
        url = url.set(drivername="postgresql+psycopg")
    return create_engine(url)


def create_moderation_schema(engine: Engine) -> None:
    """Create the moderation tables with a single registry for retries and replays."""
    with engine.begin() as connection:
        if connection.dialect.name == "postgresql":
            connection.execute(CreateSchema("moderation", if_not_exists=True))
        Base.metadata.create_all(connection)


def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def get_session() -> Iterator[Session]:
    """Provide one transaction per request, rolling back on exceptions."""
    with get_session_factory().begin() as session:
        yield session
