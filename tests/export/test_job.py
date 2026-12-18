import json
from datetime import timezone

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from ml_lifecycle.infrastructure.persistence.models import FeedbackIngestRow
from moderation.infrastructure.export.job import (
    DEFAULT_INGEST_URL,
    MAX_SKIPPED_REASONS,
    FeedbackPublishError,
    run_once,
)
from moderation.infrastructure.persistence.models import ModerationCaseRow, OutboxRow


def publish(session, handler, limit=100):
    return run_once(
        session,
        DEFAULT_INGEST_URL,
        "publisher",
        limit=limit,
        transport=httpx.MockTransport(handler),
    )


def test_empty_job_skips_http(session):
    assert publish(session, lambda request: pytest.fail("Unexpected HTTP call")) == {
        "sent": 0,
        "skipped": 0,
    }


def test_acknowledge_only_selected_rows(session, add_feedback):
    first = add_feedback()
    add_feedback()
    sent = []

    def accept(request):
        assert request.method == "POST" and str(request.url) == DEFAULT_INGEST_URL
        assert request.headers["Authorization"] == "Bearer publisher"
        sent.append(json.loads(request.content))
        return httpx.Response(202)

    result = publish(session, accept, limit=1)
    assert result == {
        "sent": 1,
        "batch_id": sent[0]["batch_id"],
        "skipped": 0,
        "skipped_reasons": [],
    }
    assert [r["feedback_id"] for r in sent[0]["records"]] == [str(first.feedback_id)]
    assert not session.in_transaction()
    times = session.scalars(select(OutboxRow.published_at).order_by(OutboxRow.id)).all()
    assert times[0].tzinfo is timezone.utc and times[1] is None


@pytest.mark.parametrize("status", [302, 401, 422, 500])
def test_rejected_batch_stays_unpublished(session, add_feedback, status):
    add_feedback()
    with pytest.raises(FeedbackPublishError, match=str(status)):
        publish(session, lambda request: httpx.Response(status))
    assert session.scalars(select(OutboxRow.published_at)).one() is None


def test_retry_after_lost_acknowledgement(
    session, add_feedback, ingest_client, ml_engine
):
    feedback = add_feedback()
    responses = []

    def forward(request):
        response = ingest_client.post(
            request.url.path,
            content=request.content,
            headers=request.headers,
        )
        assert response.status_code == 202, response.text
        responses.append(response.json())
        if len(responses) == 1:
            raise httpx.ReadTimeout("Lost acknowledgement", request=request)
        return httpx.Response(response.status_code, json=response.json())

    with pytest.raises(FeedbackPublishError):
        publish(session, forward)
    assert session.scalars(select(OutboxRow.published_at)).one() is None
    assert publish(session, forward)["sent"] == 1
    assert responses == [
        {"accepted": 1, "rejected": 0, "errors": []},
        {
            "accepted": 0,
            "rejected": 1,
            "errors": [{"record_index": 0, "reason": "duplicate"}],
        },
    ]
    assert session.scalars(select(OutboxRow.published_at)).one() is not None
    with Session(ml_engine) as ml:
        row = ml.scalars(select(FeedbackIngestRow)).one()
        assert row.feedback_id == feedback.feedback_id
        assert row.case_id == feedback.correction.case_id
        assert row.payload["corrected"]["decision"] == "ALLOW"


def test_publish_complete_rows_then_retry_repaired_row(session, add_feedback):
    first, incomplete, last = [add_feedback() for _ in range(3)]
    case = session.get(ModerationCaseRow, incomplete.correction.case_id)
    bundle = case.model_bundle_version
    case.model_bundle_version = None
    session.commit()
    rows = session.scalars(select(OutboxRow).order_by(OutboxRow.id)).all()
    sent = []

    def accept(request):
        sent.append(json.loads(request.content))
        return httpx.Response(202)

    result = publish(session, accept)
    assert result == {
        "sent": 2,
        "batch_id": sent[0]["batch_id"],
        "skipped": 1,
        "skipped_reasons": [
            {"outbox_id": rows[1].id, "reason": "missing_model_bundle_version"}
        ],
    }
    assert [r["feedback_id"] for r in sent[0]["records"]] == [
        str(first.feedback_id),
        str(last.feedback_id),
    ]
    assert rows[0].published_at == rows[2].published_at is not None
    assert rows[1].published_at is None

    case.model_bundle_version = bundle
    session.commit()
    retry = publish(session, accept)
    assert retry["sent"] == 1 and retry["skipped"] == 0
    assert [r["feedback_id"] for r in sent[1]["records"]] == [
        str(incomplete.feedback_id)
    ]
    assert rows[1].published_at is not None


def test_only_incomplete_rows_skip_http_and_bound_reasons(session, add_feedback):
    add_feedback()
    session.scalars(select(ModerationCaseRow)).one().decision = None
    for _ in range(MAX_SKIPPED_REASONS):
        session.add(OutboxRow(event_type="FeedbackRecorded", payload={}))
    session.commit()

    result = publish(session, lambda request: pytest.fail("Unexpected HTTP call"))

    assert not session.in_transaction()
    rows = session.scalars(select(OutboxRow).order_by(OutboxRow.id)).all()
    assert set(result) == {"sent", "skipped", "skipped_reasons"}
    assert result["sent"] == 0
    assert result["skipped"] == len(rows) == MAX_SKIPPED_REASONS + 1
    assert len(result["skipped_reasons"]) == MAX_SKIPPED_REASONS
    assert result["skipped_reasons"][0] == {
        "outbox_id": rows[0].id,
        "reason": "missing_decision",
    }
    assert all(row.published_at is None for row in rows)
