import json
import os
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from ml_lifecycle.domain.drift import (
    DriftReport,
    FeedbackRecord,
    compute_feedback_disagreement,
)
from ml_lifecycle.domain.training_run import TrainingRun
from ml_lifecycle.infrastructure.persistence.db import (
    create_ml_schema,
    get_engine,
    get_session_factory,
)
from ml_lifecycle.infrastructure.persistence.models import FeedbackIngestRow
from ml_lifecycle.infrastructure.persistence.repositories import (
    SqlDriftReportRepository,
    SqlTrainingRunRepository,
)

from .trainer import run_stub_training


def run_once(session: Session, window: int = 200, threshold: float = 0.15) -> dict:
    if window < 1 or not 0 <= threshold <= 1:
        raise ValueError("Expected a positive window and a threshold in [0, 1]")
    rows = session.execute(
        select(FeedbackIngestRow.feedback_id, FeedbackIngestRow.payload)
        .order_by(FeedbackIngestRow.received_at.desc(), FeedbackIngestRow.id.desc())
        .limit(window)
    ).all()
    records = [FeedbackRecord(row.payload["is_correct"]) for row in rows]
    report = DriftReport(
        "feedback_disagreement", compute_feedback_disagreement(records), threshold
    )
    SqlDriftReportRepository(session).save(report)
    summary = {
        "metric_name": report.metric_name,
        "sample_size": len(records),
        "value": report.value,
        "threshold": threshold,
        "breached": report.breached,
    }
    if not report.breached:
        session.commit()
        return summary

    dataset = sha256(b"".join(row.feedback_id.bytes for row in rows)).hexdigest()
    run = TrainingRun(uuid4(), dataset, {"window": window, "threshold": threshold})
    run.start()
    runs = SqlTrainingRunRepository(session)
    runs.save(run)
    # A failed training attempt must not erase the measurement that triggered it.
    session.commit()
    try:
        candidate = run_stub_training(session, run.id)
        session.commit()
    except Exception as exc:
        session.rollback()
        run.fail(str(exc))
        runs.save(run)
        session.commit()
        raise
    return summary | {"training_run_id": str(run.id), "candidate": candidate.version}


def main() -> None:
    window = int(os.getenv("DRIFT_WINDOW", "200"))
    threshold = float(os.getenv("DRIFT_THRESHOLD", "0.15"))
    create_ml_schema(get_engine())
    factory = get_session_factory()
    with factory() as session:
        print(json.dumps(run_once(session, window, threshold)))


if __name__ == "__main__":
    main()
