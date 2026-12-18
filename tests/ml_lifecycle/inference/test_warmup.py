from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from ml_lifecycle.infrastructure.api.main import app
from ml_lifecycle.infrastructure.inference.bundle import Bundle
from ml_lifecycle.infrastructure.inference.config import CATEGORIES
from ml_lifecycle.infrastructure.persistence.repositories import (
    SqlModelVersionRepository,
)
from ml_lifecycle.infrastructure.training.common import write_json

BODY = {"image_ref": {"storage_key": "upload", "sha256": "0" * 64}, "caption": "hello"}


@pytest.fixture
def active(ml_engine, bundle_dir, monkeypatch):
    monkeypatch.setenv("ML_WARMUP", "1")
    monkeypatch.setenv("USE_STUB", "0")
    monkeypatch.setenv("MODELS_DIR", str(bundle_dir.parent))
    monkeypatch.setenv("UPLOADS_DIR", str(bundle_dir.parent))
    (bundle_dir.parent / "upload").write_bytes(b"fixture")
    write_json(
        bundle_dir / "bundle.json",
        {"version": bundle_dir.name, "categories": CATEGORIES},
    )
    lookup = SimpleNamespace(version=bundle_dir.name)
    monkeypatch.setattr(SqlModelVersionRepository, "champion", lambda self: lookup)
    return lookup


def test_startup_warms_once_and_reuses_cached_bundle(active, monkeypatch):
    from ml_lifecycle.infrastructure.inference.image_encoder import ImageEncoder

    image = Mock()
    image.encode.return_value = dict.fromkeys(CATEGORIES, 0.2)
    load = Mock(return_value=image)
    monkeypatch.setattr(ImageEncoder, "load", load)
    with TestClient(app) as client:
        assert image.encode.call_count == 1
        assert client.get("/v1/ready").status_code == 200
        response = client.post("/v1/assess", json=BODY)
        assert (
            response.json()["signals"][0]["model_version"] == "image-" + active.version
        )
        assert image.encode.call_count == 2
        load.assert_called_once()


@pytest.mark.parametrize("failure", ["load", "probe", "directory"])
def test_unavailable_champion_fails_closed(active, monkeypatch, failure):
    bundle = Mock()
    bundle.assess.side_effect = RuntimeError("probe error")
    load = Mock(return_value=bundle)
    if failure == "load":
        load.side_effect = RuntimeError("model error")
    elif failure == "directory":
        active.version = "bundle-2025-10-20-z"
    if failure != "directory":
        monkeypatch.setattr(Bundle, "load", load)
    with TestClient(app) as client:
        assert client.get("/v1/health").status_code == 200
        assert client.get("/v1/ready").status_code == 503
        result = client.post("/v1/assess", json=BODY)
        assert result.status_code == 503
        assert result.headers["content-type"] == "application/problem+json"
        if failure != "directory":
            load.assert_called_once()


def test_stub_override_does_not_touch_models(active, monkeypatch):
    monkeypatch.setenv("USE_STUB", "1")
    load = Mock(side_effect=AssertionError("Unexpected model load"))
    monkeypatch.setattr(Bundle, "load", load)
    with TestClient(app) as client:
        assert client.get("/v1/ready").status_code == 200
        response = client.post("/v1/assess", json=BODY)
        assert response.json()["signals"][0]["model_version"] == "stub-v1"
    load.assert_not_called()


def test_concurrent_warmup_and_switch(active, bundle_dir, monkeypatch):
    from ml_lifecycle.infrastructure.inference.image_encoder import ImageEncoder

    monkeypatch.setenv("ML_WARMUP", "0")
    image = Mock()
    image.encode.return_value = dict.fromkeys(CATEGORIES, 0.2)
    load = Mock(return_value=image)
    monkeypatch.setattr(ImageEncoder, "load", load)
    with TestClient(app) as client:
        load.assert_not_called()
        monkeypatch.setenv("ML_WARMUP", "1")
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: app.state.inference.check_registry(), range(8)))
        load.assert_called_once()
        assert image.encode.call_count == 1
        active.version = "bundle-2025-10-20-b"
        other = bundle_dir.parent / active.version
        write_json(
            other / "bundle.json", {"version": active.version, "categories": CATEGORIES}
        )
        write_json(other / "fusion/config.json", {"type": "weighted_average"})
        data = client.post("/v1/assess", json=BODY).json()
        assert data["model_bundle_version"] == active.version
        assert load.call_count == 2
        assert image.encode.call_count == 3
