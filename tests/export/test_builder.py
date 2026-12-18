from datetime import timezone

import jsonschema
import pytest
from sqlalchemy import select

from moderation.infrastructure.export.builder import ExportResult, build_batch
from moderation.infrastructure.persistence.models import (
    FeedbackRow,
    ModerationCaseRow,
    OutboxRow,
)
from shared.contracts import load_contract
from shared.persistence import utc_now


def test_empty_or_ineligible_outbox(session):
    assert build_batch(session) == ExportResult(None, [], [])
    session.add_all(
        [
            OutboxRow(event_type="OtherEvent", payload={}),
            OutboxRow(
                event_type="FeedbackRecorded", payload={}, published_at=utc_now()
            ),
        ]
    )
    assert build_batch(session) == ExportResult(None, [], [])


def test_batch_resolves_feedback_and_original_decision(session, add_feedback):
    first = add_feedback()
    second = add_feedback()
    batch = build_batch(session).batch
    assert batch.batch_id.version == 4
    assert batch.produced_at.tzinfo is timezone.utc
    assert [r.feedback_id for r in batch.records] == [
        first.feedback_id,
        second.feedback_id,
    ]
    public_id = session.scalar(select(FeedbackRow.public_id).order_by(FeedbackRow.id))
    payload = batch.model_dump(mode="json")
    jsonschema.validate(payload, load_contract("feedback_export.v1.schema.json"))
    assert payload["produced_at"].endswith("Z")
    assert payload["records"][0] == {
        "feedback_id": str(public_id),
        "case_id": str(first.correction.case_id),
        "caption": "Snow on the mountain",
        "image_ref": {"storage_key": "images/42", "sha256": "a" * 64},
        "original": {
            "decision": "BLOCK",
            "primary_category": "violence",
            "model_bundle_version": "bundle-2025-01-01-a",
        },
        "corrected": {"decision": "ALLOW", "category": "nsfw"},
        "is_correct": False,
        "created_at": first.created_at.isoformat().replace("+00:00", "Z"),
    }
    assert session.scalars(select(OutboxRow.published_at)).all() == [None, None]


def test_missing_feedback_stays_pending(session, add_feedback):
    add_feedback()
    session.delete(session.scalars(select(FeedbackRow)).one())
    result = build_batch(session)
    row = session.scalars(select(OutboxRow)).one()
    assert result == ExportResult(
        None, [], [{"outbox_id": row.id, "reason": "missing_feedback"}]
    )
    assert row.published_at is None


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("decision", None, "missing_decision"),
        ("model_bundle_version", None, "missing_model_bundle_version"),
        ("caption", "  ", "missing_caption"),
        ("image_key", "", "missing_image_ref"),
        ("image_sha256", "", "missing_image_ref"),
    ],
)
def test_build_batch_skips_incomplete_middle_row(
    session, add_feedback, field, value, reason
):
    first, incomplete, last = [add_feedback() for _ in range(3)]
    case = session.get(ModerationCaseRow, incomplete.correction.case_id)
    setattr(case, field, value)
    session.commit()
    rows = session.scalars(select(OutboxRow).order_by(OutboxRow.id)).all()

    result = build_batch(session, limit=2)

    assert [record.feedback_id for record in result.batch.records] == [
        first.feedback_id,
        last.feedback_id,
    ]
    assert result.exportable_outbox_ids == [rows[0].id, rows[2].id]
    assert result.skipped == [{"outbox_id": rows[1].id, "reason": reason}]
    assert all(row.published_at is None for row in rows)


def test_invalid_outbox_data_does_not_block_later_pages(session, add_feedback):
    for payload in [{}, {"feedback_id": "bad-id"}, {"feedback_id": 42}]:
        session.add(OutboxRow(event_type="FeedbackRecorded", payload=payload))
    add_feedback()
    row = session.scalar(select(OutboxRow).order_by(OutboxRow.id.desc()))
    row.payload = row.payload | {"corrected_action": "invalid"}
    valid = add_feedback()

    result = build_batch(session, limit=1)

    assert [record.feedback_id for record in result.batch.records] == [
        valid.feedback_id
    ]
    assert [item["reason"] for item in result.skipped] == [
        "invalid_feedback_id",
        "invalid_feedback_id",
        "invalid_feedback_id",
        "invalid_record",
    ]
