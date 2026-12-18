import json
from uuid import uuid4

from fastapi.testclient import TestClient

from ml_lifecycle.infrastructure.api.main import app as ml
from shared.observability import logger


def test_metrics_require_auth_and_use_templates(app, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("API_KEYS", "reader:user")
    with TestClient(app) as client:
        assert client.get("/metrics").status_code == 401
        missing = uuid4().hex
        response = client.get("/missing/" + missing)
        assert response.status_code == 404
        assert len(response.headers["x-request-id"]) == 32
        metrics = client.get("/metrics", headers={"Authorization": "Bearer reader"})
        assert metrics.status_code == 200
        assert 'path="unmatched"' in metrics.text
        assert "post_checker_http_errors_total" in metrics.text
        assert missing not in metrics.text
        assert "/metrics" not in app.openapi()["paths"]


def test_assessment_logs_exclude_request_data(monkeypatch, caplog):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("API_KEYS", "reader:user")
    logger.addHandler(caplog.handler)
    try:
        with TestClient(ml) as client:
            response = client.post(
                "/v1/assess?token=private",
                json={"caption": "hidden"},
                headers={"Authorization": "Bearer confidential"},
            )
            assert response.status_code == 422
            metrics = client.get("/metrics", headers={"Authorization": "Bearer reader"})
    finally:
        logger.removeHandler(caplog.handler)
    record = next(
        json.loads(r.message)
        for r in caplog.records
        if r.name == logger.name and response.headers["x-request-id"] in r.message
    )
    assert record["service"] == "ml-service"
    assert record["method"] == "POST" and record["path"] == "/v1/assess"
    assert record["severity"] == "WARNING" and record["status"] == 422
    assert record["timestamp"] and record["duration_ms"] >= 0
    for private in ("hidden", "private", "confidential"):
        assert private not in str(record) + metrics.text
    assert "post_checker_assessment_errors_total" in metrics.text


def test_server_exception_does_not_log_private_parameters():
    import logging
    import sys

    from shared.observability import _redact_server_exception

    try:
        raise RuntimeError("private caption")
    except RuntimeError:
        record = logging.LogRecord(
            "uvicorn.error", 40, "", 1, "failure", (), sys.exc_info()
        )
    assert _redact_server_exception(record)
    assert "RuntimeError" in logging.Formatter().format(record)
    assert "private caption" not in logging.Formatter().format(record)
