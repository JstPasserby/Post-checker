"""Run the ordinary ML app with a private, read-only registry for this process."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from ml_lifecycle.domain.metrics import Metrics
from ml_lifecycle.domain.model_version import ModelStage, ModelVersion
from ml_lifecycle.infrastructure.persistence.db import create_ml_schema
from ml_lifecycle.infrastructure.persistence.repositories import (
    SqlModelVersionRepository,
)

VERSION = "bundle-2026-12-18-b"


def seed_demo(path: Path, real: bool):
    # Never use DATABASE_URL or a host registry as the writable database.
    engine = create_engine(f"sqlite:///{path}")
    try:
        create_ml_schema(engine)
        if real:
            bundle = Path("/app/artifacts/bundles") / VERSION
            metadata = json.loads((bundle / "bundle.json").read_text())
            if (
                metadata["version"] != VERSION
                or not (bundle / "text/model.safetensors").is_file()
            ):
                raise RuntimeError("Expected the complete T8 bundle B")
            with Session(engine) as session, session.begin():
                SqlModelVersionRepository(session).save(
                    ModelVersion(
                        version=VERSION,
                        stage=ModelStage.CHAMPION,
                        training_run_id=None,
                        artifact_path=str(bundle),
                        metrics=Metrics(**metadata["metrics"]),
                    )
                )
    finally:
        engine.dispose()


if __name__ == "__main__":
    mode = os.environ["DEMO_MODE"]
    if mode not in ("real", "stub"):
        raise SystemExit("Unknown demo mode")
    with TemporaryDirectory() as directory:
        db = Path(directory) / "demo.sqlite"
        seed_demo(db, mode == "real")
        os.environ.update(
            DATABASE_URL=f"sqlite:///file:{db}?mode=ro&uri=true",
            ML_WARMUP="1",
            USE_STUB="0" if mode == "real" else "1",
        )
        uvicorn.run(
            "ml_lifecycle.infrastructure.api.main:app",
            host="0.0.0.0",
            port=8001,
            access_log=False,
        )
