from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from ml_lifecycle.infrastructure.inference.config import CATEGORIES, read_json
from ml_lifecycle.infrastructure.persistence.db import create_ml_schema
from ml_lifecycle.infrastructure.persistence.models import ModelVersionRow
from ml_lifecycle.infrastructure.training.common import metrics, write_json
from ml_lifecycle.infrastructure.training.register_bundle import register_bundle


def test_register_bundle(ml_engine, bundle_dir):
    create_ml_schema(ml_engine)
    with Session(ml_engine) as session, session.begin():
        model = register_bundle(session, bundle_dir)
        row = session.get(ModelVersionRow, model.version)
        assert row.stage == "CANDIDATE"
        assert row.artifact_path == str(bundle_dir.resolve())
        assert row.metrics == read_json(bundle_dir / "bundle.json")["metrics"]
        assert row.metrics["f1_macro"] == 0
        assert (bundle_dir / "README.md").exists()
        with pytest.raises(ValueError, match="already exists"):
            register_bundle(session, bundle_dir)
        with pytest.raises(ValueError, match="Invalid bundle version"):
            register_bundle(session, bundle_dir.parent / "invalid")


def test_register_prefers_evaluated_fusion(ml_engine, tiny_text):
    create_ml_schema(ml_engine)
    data = dict(f1_macro=0.7, precision=0.6, recall=0.8, auc=0.9)
    write_json(tiny_text / "text/metrics.json", data)
    write_json(tiny_text / "fusion/metrics.json", data | {"f1_macro": 0.8})
    with Session(ml_engine) as session, session.begin():
        assert register_bundle(session, tiny_text).metrics.f1_macro == 0.8


def test_evaluate_bundle(tiny_text, capsys):
    from ml_lifecycle.infrastructure.training.evaluate_bundle import evaluate

    result = evaluate(tiny_text, Path(__file__).parent / "fixtures/comments.csv")
    output = capsys.readouterr().out
    assert "category P R F1" in output
    for c in CATEGORIES:
        assert c in output
        assert set(result["per_category"][c]) == {"p", "r", "f1"}


def test_metrics_macro_auc_with_ties_and_absent_classes():
    result = metrics([[0, 0, 0, 0], [1, 1, 0, 0]], [[0.3] * 4, [0.9, 0.3, 0.1, 0.1]])
    assert result["auc"] == 0.75
    assert result["f1_macro"] == 0.25
