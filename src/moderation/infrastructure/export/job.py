import json
import os

import httpx
from sqlalchemy import update
from sqlalchemy.orm import Session

from moderation.infrastructure.persistence.db import get_session_factory
from moderation.infrastructure.persistence.models import OutboxRow
from shared.persistence import utc_now

from .builder import build_batch

DEFAULT_INGEST_URL = "http://ml-service:8001/v1/ingest/feedback"
MAX_SKIPPED_REASONS = 10


class FeedbackPublishError(Exception):
    """The ingest service did not acknowledge the batch."""


def run_once(
    session: Session,
    ingest_url: str,
    service_token: str,
    limit: int = 100,
    *,
    transport: httpx.BaseTransport | None = None,
) -> dict:
    """Own one transaction and acknowledge only the rows sent in this batch."""
    try:
        result = build_batch(session, limit)
        batch = result.batch
        report = {"sent": 0, "skipped": len(result.skipped)}
        if batch is not None or result.skipped:
            report["skipped_reasons"] = result.skipped[:MAX_SKIPPED_REASONS]
        if batch is None:
            session.commit()
            return report
        with httpx.Client(transport=transport) as client:
            response = client.post(
                ingest_url,
                headers={"Authorization": f"Bearer {service_token}"},
                json=batch.model_dump(mode="json"),
            )
        if not response.is_success:
            raise FeedbackPublishError(f"Ingest returned HTTP {response.status_code}")

        session.execute(
            update(OutboxRow)
            .where(OutboxRow.id.in_(result.exportable_outbox_ids))
            .values(published_at=utc_now())
        )
        session.commit()
        return report | {"sent": len(batch.records), "batch_id": str(batch.batch_id)}
    except httpx.RequestError as exc:
        session.rollback()
        raise FeedbackPublishError("Could not reach feedback ingest") from exc
    except Exception:
        session.rollback()
        raise


def main() -> None:
    url = os.getenv("MODERATION_INGEST_URL", DEFAULT_INGEST_URL)
    token = os.environ["SERVICE_API_KEY"]
    factory = get_session_factory()
    with factory() as session:
        print(json.dumps(run_once(session, url, token)))


if __name__ == "__main__":
    main()
