import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest

from moderation.infrastructure.export.schemas import FeedbackExportBatch
from shared.contracts import load_contract

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_NAME = "feedback_export.v1.schema.json"
SCHEMA = load_contract(SCHEMA_NAME)


def test_export_matches_committed_schema(tmp_path):
    output = tmp_path / SCHEMA_NAME
    subprocess.run(
        [
            sys.executable,
            ROOT / "scripts/export_schemas.py",
            "--feedback-output",
            output,
        ],
        check=True,
    )
    assert output.read_bytes() == (ROOT / "contracts" / SCHEMA_NAME).read_bytes()


def test_valid_feedback_export(feedback_batch):
    jsonschema.validate(feedback_batch, SCHEMA)
    batch = FeedbackExportBatch.model_validate(feedback_batch)
    assert batch.model_dump(mode="json") == feedback_batch


def test_export_requires_original_bundle(feedback_batch):
    del feedback_batch["records"][0]["original"]["model_bundle_version"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(feedback_batch, SCHEMA)


def test_unknown_version_rejected_by_ingest(ingest_client, feedback_batch):
    feedback_batch["schema_version"] = "feedback_export.v2"
    response = ingest_client.post(
        "/v1/ingest/feedback",
        json=feedback_batch,
        headers={"Authorization": "Bearer publisher"},
    )
    assert response.status_code == 422
