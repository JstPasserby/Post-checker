import os
from io import BytesIO
from pathlib import Path

import jsonschema
import pytest
from PIL import Image
from sqlalchemy.orm import Session

from ml_lifecycle.infrastructure.inference.bundle import Bundle
from ml_lifecycle.infrastructure.inference.config import CATEGORIES, read_json
from ml_lifecycle.infrastructure.inference.fusion import Fusion, make_mlp
from ml_lifecycle.infrastructure.training.common import write_json
from ml_lifecycle.infrastructure.training.register_bundle import register_bundle
from shared.contracts import load_contract

BODY = {
    "image_ref": {"storage_key": "test.png", "sha256": "b" * 64},
    "caption": "a park",
}


def picture(fmt="PNG"):
    stream = BytesIO()
    Image.new("RGB", (16, 16), "white").save(stream, format=fmt)
    return stream.getvalue()


def check_scores(scores):
    assert tuple(scores) == CATEGORIES
    assert all(0 <= score <= 1 for score in scores.values())


def test_bundle_load_missing_dir(tmp_path):
    with pytest.raises(FileNotFoundError, match="Bundle directory not found"):
        Bundle.load("bundle-2025-01-01-c", tmp_path)


def test_text_encoder_smoke(tiny_text):
    from ml_lifecycle.infrastructure.inference.text_encoder import TextEncoder

    model = TextEncoder.load(tiny_text.name, tiny_text.parent)
    check_scores(model.encode("a park"))


@pytest.mark.slow
@pytest.mark.skipif(os.getenv("CLIP_SKIP") == "1", reason="Skipping pretrained CLIP")
def test_image_encoder_smoke(bundle_dir):
    from ml_lifecycle.infrastructure.inference.image_encoder import ImageEncoder

    path = bundle_dir / "image/config.json"
    config = read_json(path)
    if Path("artifacts/pretrained/clip/config.json").is_file():
        config["model"] = "artifacts/pretrained/clip"
        write_json(path, config)
    encoder = ImageEncoder.load(bundle_dir.name, bundle_dir.parent)
    check_scores(encoder.encode(picture()))
    check_scores(encoder.encode(picture("JPEG")))
    with pytest.raises(ValueError, match="JPEG or PNG"):
        encoder.encode(picture("GIF"))


def test_fusion_weighted(bundle_dir):
    path = bundle_dir / "fusion/config.json"
    write_json(
        path, {"type": "weighted_average", "weights": {"violence": [0.75, 0.25]}}
    )
    fusion = Fusion.load(bundle_dir.name, bundle_dir.parent)
    scores = fusion.fuse(dict.fromkeys(CATEGORIES, 0.8), dict.fromkeys(CATEGORIES, 0.2))
    assert scores == pytest.approx(dict.fromkeys(CATEGORIES, 0.5) | {"violence": 0.65})


def test_fusion_mlp(bundle_dir):
    import torch

    path = bundle_dir / "fusion"
    write_json(path / "config.json", {"type": "mlp"})
    model = make_mlp()
    torch.save(model.state_dict(), path / "model.pt")
    fusion = Fusion.load(bundle_dir.name, bundle_dir.parent)
    text = dict(zip(CATEGORIES, [0.1, 0.2, 0.3, 0.4]))
    image = dict(zip(reversed(CATEGORIES), [0.5, 0.6, 0.7, 0.8]))
    scores = fusion.fuse(text, image)
    check_scores(scores)
    expected = model(torch.tensor([0.1, 0.2, 0.3, 0.4, 0.8, 0.7, 0.6, 0.5])).sigmoid()
    assert list(scores.values()) == pytest.approx(expected.tolist())


@pytest.fixture
def promoted(ingest_client, ml_engine, tiny_text, monkeypatch):
    monkeypatch.setenv("API_KEYS", "owner:admin")
    monkeypatch.setenv("USE_STUB", "0")
    monkeypatch.setenv("ML_WARMUP", "0")
    monkeypatch.setenv("MODELS_DIR", str(tiny_text.parent))
    monkeypatch.setenv("UPLOADS_DIR", str(tiny_text.parent / "uploads"))
    with Session(ml_engine) as session, session.begin():
        register_bundle(session, tiny_text)
    res = ingest_client.post(
        f"/v1/models/{tiny_text.name}/promote",
        json={"reason": "Test promotion"},
        headers={"Authorization": "Bearer owner"},
    )
    assert res.status_code == 200, res.text
    return ingest_client


def test_assess_uses_bundle(promoted, tiny_text, monkeypatch):
    from ml_lifecycle.infrastructure.inference.image_encoder import ImageEncoder

    # Exercise real text + fusion without any remote weights in the API test.
    calls = []

    class ImageFixture:
        def encode(self, data):
            assert data == picture()
            return dict.fromkeys(CATEGORIES, 0.2)

    def load(version, root):
        calls.append(version)
        return ImageFixture()

    monkeypatch.setattr(ImageEncoder, "load", load)
    uploads = tiny_text.parent / "uploads"
    uploads.mkdir()
    (uploads / "test.png").write_bytes(picture())
    for _ in range(2):
        response = promoted.post("/v1/assess", json=BODY)
        assert response.status_code == 200, response.text
        body = response.json()
        jsonschema.validate(body, load_contract("assess.v1.schema.json"))
        assert body["model_bundle_version"] == tiny_text.name
        check_scores({s["category"]: s["score"] for s in body["signals"]})
        assert all(
            s["model_version"] == f"fusion-{tiny_text.name}" for s in body["signals"]
        )
    assert calls == [tiny_text.name]


def test_assess_falls_back_to_stub(promoted, tiny_text, monkeypatch, caplog):
    monkeypatch.setenv("MODELS_DIR", str(tiny_text.parent / "missing"))
    response = promoted.post("/v1/assess", json=BODY)
    assert response.status_code == 200
    assert "Missing bundle directory" in caplog.text
    assert response.json()["model_bundle_version"] == tiny_text.name
    assert {s["model_version"] for s in response.json()["signals"]} == {"stub-v1"}
    monkeypatch.setenv("MODELS_DIR", str(tiny_text.parent))
    monkeypatch.setenv("USE_STUB", "1")
    assert (
        promoted.post("/v1/assess", json=BODY).json()["signals"]
        == response.json()["signals"]
    )


def test_assess_missing_image_or_outside_uploads(promoted, tiny_text):
    for key in (
        "missing",
        f"../{tiny_text.name}/bundle.json",
        str(tiny_text / "bundle.json"),
    ):
        body = BODY | {"image_ref": BODY["image_ref"] | {"storage_key": key}}
        result = promoted.post("/v1/assess", json=body)
        assert result.status_code == 400
        assert result.headers["content-type"] == "application/problem+json"
        assert result.json()["detail"] == "image not found"
