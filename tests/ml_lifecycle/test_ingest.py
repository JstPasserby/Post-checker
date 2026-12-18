from datetime import timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from ml_lifecycle.infrastructure.persistence.models import FeedbackIngestRow

PATH = "/v1/ingest/feedback"
AUTH = {"Authorization": "Bearer publisher"}


def test_persist_valid_batch(ingest_client, ml_engine, feedback_batch):
    response = ingest_client.post(PATH, headers=AUTH, json=feedback_batch)
    assert response.status_code == 202
    assert response.json() == {"accepted": 1, "rejected": 0, "errors": []}
    assert inspect(ml_engine).get_table_names(schema="ml_lifecycle") == [
        "drift_report",
        "feedback_ingest",
        "model_version",
        "training_run",
    ]
    assert not FeedbackIngestRow.__table__.foreign_keys
    with Session(ml_engine) as session:
        row = session.scalars(select(FeedbackIngestRow)).one()
        record = feedback_batch["records"][0]
        assert row.feedback_id == UUID(record["feedback_id"])
        assert row.case_id == UUID(record["case_id"])
        assert row.payload == record
        assert row.id.version == 4
        assert row.received_at.tzinfo is timezone.utc


def test_duplicates_across_and_within_batches(ingest_client, ml_engine, feedback_batch):
    assert (
        ingest_client.post(PATH, headers=AUTH, json=feedback_batch).status_code == 202
    )
    record = feedback_batch["records"][0]
    new_record = record | {"feedback_id": str(uuid4())}
    second = feedback_batch | {
        "batch_id": str(uuid4()),
        "records": [new_record, record | {"caption": "changed"}, new_record],
    }
    result = ingest_client.post(PATH, headers=AUTH, json=second)
    assert result.status_code == 202
    assert result.json() == {
        "accepted": 1,
        "rejected": 2,
        "errors": [
            {"record_index": 1, "reason": "duplicate"},
            {"record_index": 2, "reason": "duplicate"},
        ],
    }
    with Session(ml_engine) as session:
        records = session.scalars(select(FeedbackIngestRow.payload)).all()
        assert len(records) == 2 and record in records and new_record in records


@pytest.mark.parametrize(
    ("token", "status"),
    [(None, 401), ("unknown", 401), ("client", 403), ("reviewer", 403)],
)
def test_ingest_requires_service(ingest_client, feedback_batch, token, status):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    assert (
        ingest_client.post(PATH, headers=headers, json=feedback_batch).status_code
        == status
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"feedback_id": "bad-id"},
        {"case_id": "bad-id"},
        {"created_at": "2025-02-30T12:00:00Z"},
        {"created_at": "2026-12-18T12:00:00"},
        {"original": {"decision": "ALLOW"}},
        {"is_correct": "false"},
        {"comment": "unexpected"},
    ],
)
def test_malformed_record_rejects_entire_batch(
    ingest_client, ml_engine, feedback_batch, changes
):
    records = feedback_batch["records"]
    records.append(records[0] | changes)
    response = ingest_client.post(PATH, headers=AUTH, json=feedback_batch)
    assert response.status_code == 422
    with Session(ml_engine) as session:
        assert session.scalar(select(FeedbackIngestRow)) is None


@pytest.mark.parametrize(
    "changes", [{"schema_version": "feedback_export.v0"}, {"records": []}]
)
def test_invalid_batch_envelope(ingest_client, ml_engine, feedback_batch, changes):
    response = ingest_client.post(PATH, headers=AUTH, json=feedback_batch | changes)
    assert response.status_code == 422
    with Session(ml_engine) as session:
        assert session.scalar(select(FeedbackIngestRow)) is None
