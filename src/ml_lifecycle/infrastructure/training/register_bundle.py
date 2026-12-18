import argparse
import re
from dataclasses import asdict
from pathlib import Path

from sqlalchemy.orm import Session

from ml_lifecycle.domain.metrics import Metrics
from ml_lifecycle.domain.model_version import BUNDLE_PATTERN, ModelStage, ModelVersion
from shared.persistence import utc_now

from ..inference.config import CATEGORIES, read_json
from ..persistence.db import create_ml_schema, get_engine, get_session_factory
from ..persistence.repositories import SqlModelVersionRepository, lock_registry
from .common import write_json


def _summarize(bundle: Path, manifest: dict) -> tuple[Metrics, str]:
    reports = {}
    for name in ("fusion", "text", "image"):
        path = bundle / name / "metrics.json"
        if path.exists():
            reports[name] = read_json(path)
    reports["manifest"] = manifest.get("metrics", {})
    for name, report in reports.items():
        if "f1_macro" in report:
            return Metrics(
                f1_macro=report["f1_macro"],
                precision=report["precision"],
                recall=report["recall"],
                auc=report["auc"] if report["auc"] is not None else 0.0,
            ), name
    # The registry requires numeric values even for an unevaluated zero-shot demo.
    return Metrics(0.0, 0.0, 0.0, 0.0), "none (unevaluated, zeros are placeholders)"


def register_bundle(session: Session, bundle: Path) -> ModelVersion:
    bundle = bundle.resolve()
    version = bundle.name
    if not re.fullmatch(BUNDLE_PATTERN, version):
        raise ValueError(f"Invalid bundle version: {version}")
    lock_registry(session)
    repo = SqlModelVersionRepository(session)
    if repo.get(version):
        raise ValueError(f"Bundle {version} already exists")
    path = bundle / "bundle.json"
    manifest = read_json(path) if path.exists() else {}
    if manifest and (
        manifest["version"] != version or tuple(manifest["categories"]) != CATEGORIES
    ):
        raise ValueError("Manifest version or categories do not match")
    image = read_json(bundle / "image/config.json")
    if (
        not image.get("model")
        or not image.get("neutral_prompt")
        or set(image["prompts"]) != set(CATEGORIES)
    ):
        raise ValueError("Invalid CLIP configuration")
    fusion = read_json(bundle / "fusion/config.json")["type"]
    if fusion not in ("mlp", "weighted_average"):
        raise ValueError("Unknown fusion type")
    text = bundle / "text"
    if fusion == "mlp" and not (bundle / "fusion/model.pt").is_file():
        raise ValueError("Missing MLP weights")
    if text.exists() or fusion == "mlp":
        if not (
            (text / "config.json").is_file()
            and (text / "tokenizer").is_dir()
            and any(
                (text / file).is_file()
                for file in ("model.safetensors", "pytorch_model.bin")
            )
        ):
            raise ValueError("Incomplete text model")
    metrics, source = _summarize(bundle, manifest)
    model = ModelVersion(
        version=version,
        stage=ModelStage.CANDIDATE,
        training_run_id=None,
        artifact_path=str(bundle),
        metrics=metrics,
    )
    write_json(
        path,
        {
            "version": version,
            "created_at": manifest.get(
                "created_at", utc_now().isoformat().replace("+00:00", "Z")
            ),
            "categories": list(CATEGORIES),
            "metrics": asdict(metrics),
        },
    )
    summary = bundle / "README.md"
    if not summary.exists():
        description = (
            f"The text classifier and image scores use {fusion} fusion."
            if text.exists()
            else "Only image scores are used. The demo has no text classifier."
        )
        summary.write_text(
            f"# {version}\n\n"
            f"Image encoder uses `{image['model']}`. "
            f"{description}\n\n"
            f"Registry metrics source is {source}. See `bundle.json` for scores.\n",
            encoding="utf-8",
        )
    repo.save(model)
    session.flush()
    return model


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--stage", choices=["CANDIDATE"], default="CANDIDATE")
    args = parser.parse_args()
    create_ml_schema(get_engine())
    with get_session_factory().begin() as session:
        model = register_bundle(session, args.bundle)
    print(f"Registered {model.version} {model.stage.value} at {model.artifact_path}")


if __name__ == "__main__":
    main()
