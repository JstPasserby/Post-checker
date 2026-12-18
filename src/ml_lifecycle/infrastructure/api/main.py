import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from starlette.concurrency import run_in_threadpool

from ml_lifecycle.infrastructure.persistence.db import create_ml_schema, get_engine
from shared.observability import ml as telemetry

from .auth import current_role
from .errors import install_handlers
from .inference import Inference, warmup_enabled
from .routers.assess import router as assess_router
from .routers.ingest import router as ingest_router
from .routers.models import router as models_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.getenv("DATABASE_URL"):
        create_ml_schema(get_engine())
    app.state.inference = Inference()
    if warmup_enabled():
        try:
            await run_in_threadpool(app.state.inference.check_registry)
        except HTTPException:
            # Keep liveness available. The failed version stays unavailable.
            pass
    yield


app = FastAPI(title="ML Service", lifespan=lifespan)
app.state.inference = Inference()
install_handlers(app)
telemetry.install(app, current_role)
app.include_router(models_router)
app.include_router(assess_router)
app.include_router(ingest_router)


@app.get("/v1/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/ready")
def ready() -> dict[str, str]:
    app.state.inference.check_registry()
    return {"status": "ready"}
