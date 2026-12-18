"""Measure a local checkpoint in a fresh process without changing registry state."""

import argparse
import json
import os
import sys
from hashlib import sha256
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch


def measure(bundle: Path, warmup: bool):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from fastapi.testclient import TestClient
    from PIL import Image

    from ml_lifecycle.infrastructure.api.main import app
    from ml_lifecycle.infrastructure.persistence.repositories import (
        SqlModelVersionRepository,
    )

    with TemporaryDirectory() as tmp:
        image = Path(tmp) / "probe.png"
        Image.new("RGB", (16, 16), "white").save(image)
        body = {
            "image_ref": {
                "storage_key": image.name,
                "sha256": sha256(image.read_bytes()).hexdigest(),
            },
            "caption": "A sunny park",
        }
        env = dict(
            DATABASE_URL=f"sqlite:///{tmp}/db.sqlite",
            MODELS_DIR=str(bundle.parent),
            UPLOADS_DIR=tmp,
            USE_STUB="0",
            ML_WARMUP=str(int(warmup)),
        )
        lookup = SimpleNamespace(version=bundle.name)
        with (
            patch.dict(os.environ, env),
            patch.object(SqlModelVersionRepository, "champion", return_value=lookup),
        ):
            start = perf_counter()
            with TestClient(app) as client:
                startup = (perf_counter() - start) * 1000
                timings = []
                for _ in range(6):
                    start = perf_counter()
                    response = client.post("/v1/assess", json=body)
                    timings.append((perf_counter() - start) * 1000)
                    response.raise_for_status()
                    if any(
                        s["model_version"] == "stub-v1"
                        for s in response.json()["signals"]
                    ):
                        raise RuntimeError("Expected real inference")
                client.get("/v1/ready").raise_for_status()
    return {
        "version": bundle.name,
        "warmup": warmup,
        "startup_ms": startup,
        "first_ms": timings[0],
        "cached_ms": timings[1:],
        "cached_median_ms": median(timings[1:]),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--warmup", action="store_true")
    print(json.dumps(measure(**vars(parser.parse_args())), indent=2))
