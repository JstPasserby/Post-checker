import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from moderation.infrastructure.persistence.db import (
    create_moderation_schema,
    get_engine,
)
from shared.observability import moderation as telemetry

from .deps import current_user, get_policy_loader
from .errors import install_handlers
from .routers import cases, feedback, posts, uploads


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_policy_loader.cache_clear()
    get_policy_loader()
    if os.getenv("DATABASE_URL"):
        create_moderation_schema(get_engine())
    yield


app = FastAPI(title="Moderation API", lifespan=lifespan, openapi_url=None)
install_handlers(app)
telemetry.install(app, current_user)
for router in (uploads.router, posts.router, cases.router, feedback.router):
    app.include_router(router, prefix="/v1")


@app.get("/v1/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/ready")
async def ready() -> dict[str, str]:
    return {"status": "ready"}
