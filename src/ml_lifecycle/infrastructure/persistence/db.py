import os
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, inspect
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


def create_ml_schema(engine: Engine) -> None:
    """Create feedback, drift, training and registry tables from ML metadata."""
    # Standalone SQLite files have no attached schema, unlike the test fixture.
    if (
        engine.dialect.name == "sqlite"
        and "ml_lifecycle" not in inspect(engine).get_schema_names()
    ):
        engine.update_execution_options(schema_translate_map={"ml_lifecycle": None})
    with engine.begin() as connection:
        if connection.dialect.name == "postgresql":
            connection.execute(CreateSchema("ml_lifecycle", if_not_exists=True))
        Base.metadata.create_all(connection)


def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def get_session() -> Iterator[Session | None]:
    if not os.getenv("DATABASE_URL"):
        yield None
        return
    factory = get_session_factory()
    with factory() as session:
        yield session
