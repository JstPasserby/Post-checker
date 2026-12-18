import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from ml_lifecycle.infrastructure.persistence.db import create_ml_schema, get_engine

from .errors import install_handlers
from .routers.assess import router as assess_router
from .routers.ingest import router as ingest_router
from .routers.models import router as models_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.getenv("DATABASE_URL"):
        create_ml_schema(get_engine())
    yield


app = FastAPI(title="ML Service", lifespan=lifespan)
install_handlers(app)
app.include_router(models_router)
app.include_router(assess_router)
app.include_router(ingest_router)


@app.get("/v1/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/ready")
async def ready() -> dict[str, str]:
    return {"status": "ready"}
