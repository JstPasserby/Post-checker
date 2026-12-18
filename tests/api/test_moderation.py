import json
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from threading import Barrier
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from moderation.infrastructure.api import deps
from moderation.infrastructure.api.main import app
from moderation.infrastructure.ml_client.acl import AssessmentACL
from moderation.infrastructure.persistence.db import create_moderation_schema
from moderation.infrastructure.persistence.models import (
    FeedbackRow,
    IdempotencyKeyRow,
    ModerationCaseRow,
    OutboxRow,
)
from moderation.infrastructure.persistence.outbox import SqlOutbox

USER = {"Authorization": "Bearer client"}
MODERATOR = {"Authorization": "Bearer reviewer"}
BODY = {"image_ref": {"storage_key": "photo", "sha256": "a" * 64}, "caption": "Caption"}
VALID = json.loads(
    (Path(__file__).parents[1] / "contracts/fixtures/assess_valid.json").read_text()
)


def headers(role=USER):
    return {**role, "Idempotency-Key": str(uuid4())}


@pytest.fixture
def engine(tmp_path_factory):
    # Independent connections share the same database during concurrent requests.
    path = tmp_path_factory.mktemp("db") / "moderation.sqlite"
    engine = create_engine(
        "sqlite://", poolclass=NullPool, connect_args={"check_same_thread": False}
    )

    @event.listens_for(engine, "connect")
    def setup(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("ATTACH DATABASE ? AS moderation", (str(path),))

    create_moderation_schema(engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def calls():
    return []


@pytest.fixture
def ml_failures():
    return []


@pytest.fixture
def client(engine, calls, ml_failures, monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("API_KEYS", "client:user,reviewer:moderator")
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path))
    monkeypatch.delenv("POLICY_PATH", raising=False)

    def session():
        with Session(engine) as db, db.begin():
            yield db

    def stub(request):
        calls.append(request)
        if ml_failures:
            return httpx.Response(ml_failures.pop(0))
        return httpx.Response(200, json=VALID)

    with httpx.Client(transport=httpx.MockTransport(stub)) as ml:
        app.dependency_overrides[deps.get_session] = session
        app.dependency_overrides[deps.get_assessment_provider] = lambda: AssessmentACL(
            ml
        )
        try:
            with TestClient(app) as client:
                yield client
        finally:
            app.dependency_overrides.clear()


def assert_problem(response, status, kind):
    assert response.status_code == status, response.text
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert set(body) == {"type", "title", "status", "detail", "instance"}
    assert body["type"] == kind
    assert body["status"] == status
    assert body["instance"] == response.request.url.path
    assert body["title"] and body["detail"]


def test_create_and_replay(client, calls, engine):
    key = headers()
    first = client.post("/v1/posts", json=BODY, headers=key)
    assert first.status_code == 201, first.text
    post = first.json()
    assert post["status"] == "DECIDED"
    assert post["created_at"].endswith("Z")
    assert post["decision"]["action"] == "BLOCK"
    assert post["decision"]["policy_version"] == "policy.v1"
    again = client.post("/v1/posts", json=dict(reversed(BODY.items())), headers=key)
    assert again.status_code == 201 and again.json() == post
    assert again.content == first.content
    conflict = client.post("/v1/posts", json=BODY | {"caption": "changed"}, headers=key)
    assert_problem(conflict, 409, "idempotency-key-conflict")
    assert len(calls) == 1
    assert calls[0].extensions["timeout"]["read"] == 10
    with Session(engine) as db:
        assert db.scalars(select(ModerationCaseRow.id)).one() == UUID(post["case_id"])
    case = client.get(f"/v1/cases/{post['case_id']}", headers=USER).json()
    assert case["decision"] == post["decision"]
    assert case["assessment"]["signals"] == VALID["signals"]
    assert case["assessment"]["produced_at"].endswith("Z")
    assert case["feedback"] == []


@pytest.mark.parametrize(
    ("ml_status", "status", "kind"),
    [
        (422, 502, "ml-contract-error"),
        (503, 503, "ml-unavailable"),
        (504, 504, "ml-timeout"),
    ],
)
def test_ml_failure_retries_same_case_then_replays_success(
    client, engine, calls, ml_failures, ml_status, status, kind
):
    key = headers()
    ml_failures.append(ml_status)
    failed = client.post("/v1/posts", json=BODY, headers=key)
    assert_problem(failed, status, kind)
    with Session(engine) as db:
        row = db.scalars(select(ModerationCaseRow)).one()
        assert row.status == "FAILED_ASSESSMENT"
        assert row.decision is None and not row.signals
        case_id, created_at = row.id, row.created_at
        entry = db.scalars(select(IdempotencyKeyRow)).one()
        assert entry.case_id == case_id
        assert entry.response_status is None
        assert db.scalar(select(IdempotencyKeyRow.response_body.is_(None)))
        reserved_at = entry.created_at

    success = client.post("/v1/posts", json=BODY, headers=key)
    assert success.status_code == 201
    assert UUID(success.json()["case_id"]) == case_id
    replay = client.post("/v1/posts", json=BODY, headers=key)
    assert replay.status_code == 201 and replay.content == success.content

    assert len(calls) == 2
    with Session(engine) as db:
        row = db.scalars(select(ModerationCaseRow)).one()
        assert row.id == case_id and row.created_at == created_at
        assert row.status == "DECIDED"
        assert row.decision is not None and len(row.signals) == 4
        entry = db.scalars(select(IdempotencyKeyRow)).one()
        assert entry.case_id == case_id and entry.created_at == reserved_at
        assert entry.response_status == 201
        assert entry.response_body == success.json()


def test_repeated_failure_preserves_binding_and_rejects_changed_body(
    client, engine, calls, ml_failures
):
    key = headers()
    ml_failures.extend([503, 503])
    for _ in range(2):
        assert client.post("/v1/posts", json=BODY, headers=key).status_code == 503
    changed = client.post("/v1/posts", json=BODY | {"caption": "changed"}, headers=key)
    assert_problem(changed, 409, "idempotency-key-conflict")
    assert len(calls) == 2
    with Session(engine) as db:
        case_id = db.scalars(select(ModerationCaseRow.id)).one()
        entry = db.scalars(select(IdempotencyKeyRow)).one()
        assert entry.case_id == case_id
        assert entry.response_status is None and entry.response_body is None


def test_retry_after_case_closed_rejects_before_ml(client, engine, calls, ml_failures):
    key = headers()
    ml_failures.append(503)
    assert client.post("/v1/posts", json=BODY, headers=key).status_code == 503

    with Session(engine) as db, db.begin():
        case = db.scalars(select(ModerationCaseRow)).one()
        case.status = "CLOSED"
        case_id = case.id

    retry = client.post("/v1/posts", json=BODY, headers=key)
    assert_problem(retry, 409, "invalid-transition")
    assert len(calls) == 1
    with Session(engine) as db:
        assert db.scalars(select(ModerationCaseRow.status)).one() == "CLOSED"
        entry = db.scalars(select(IdempotencyKeyRow)).one()
        assert entry.case_id == case_id and entry.response_status is None


@pytest.mark.parametrize("retry", [False, True])
def test_concurrent_submissions_share_one_decision(
    client, engine, calls, ml_failures, retry
):
    key = headers()
    start = Barrier(4, timeout=10)

    def submit():
        start.wait()
        return client.post("/v1/posts", json=BODY, headers=key)

    if retry:
        ml_failures.append(503)
        assert client.post("/v1/posts", json=BODY, headers=key).status_code == 503
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(submit) for _ in range(4)]
        responses = [future.result() for future in futures]

    assert len(calls) == (2 if retry else 1)
    assert all(response.status_code == 201 for response in responses)
    assert len({response.content for response in responses}) == 1
    with Session(engine) as db:
        case_id = db.scalars(select(ModerationCaseRow.id)).one()
        assert case_id == UUID(responses[0].json()["case_id"])
        entry = db.scalars(select(IdempotencyKeyRow)).one()
        assert entry.case_id == case_id and entry.response_status == 201
        assert entry.response_body == responses[0].json()


def test_validation_and_auth(client, calls):
    for route in ["health", "ready"]:
        assert client.get(f"/v1/{route}").status_code == 200
    for auth in [{}, {"Authorization": "Bearer invalid"}]:
        assert_problem(
            client.post("/v1/posts", json=BODY, headers=auth), 401, "not-authenticated"
        )
    assert_problem(client.get("/v1/cases"), 401, "not-authenticated")
    assert_problem(
        client.post("/v1/posts", json=BODY, headers=headers(MODERATOR)),
        403,
        "forbidden",
    )
    for key in [USER, USER | {"Idempotency-Key": "bad"}]:
        assert_problem(
            client.post("/v1/posts", json=BODY, headers=key),
            400,
            "invalid-idempotency-key",
        )
    for invalid in [{"image_ref": BODY["image_ref"]}, BODY | {"extra": "field"}]:
        assert_problem(
            client.post("/v1/posts", json=invalid, headers=headers()),
            422,
            "schema-violation",
        )
    assert_problem(
        client.post("/v1/posts", json=BODY | {"caption": " "}, headers=headers()),
        400,
        "domain-error",
    )
    assert not calls


def test_cursor_and_not_found(client):
    ids = {
        client.post("/v1/posts", json=BODY, headers=headers()).json()["case_id"]
        for _ in range(3)
    }
    first = client.get("/v1/cases?limit=2&status=DECIDED", headers=USER).json()
    assert len(first["items"]) == 2
    assert first["next_cursor"] == first["items"][-1]["case_id"]
    second = client.get(
        "/v1/cases", params={"cursor": first["next_cursor"]}, headers=MODERATOR
    ).json()
    assert len(second["items"]) == 1
    assert second["next_cursor"] is None
    assert {row["case_id"] for row in first["items"] + second["items"]} == ids
    assert client.get("/v1/cases?status=PENDING", headers=USER).json()["items"] == []
    assert_problem(
        client.get("/v1/cases?limit=201", headers=USER), 422, "schema-violation"
    )
    assert_problem(client.get(f"/v1/cases/{uuid4()}", headers=USER), 404, "not-found")


def test_feedback_roles_idempotency_and_outbox(client, engine):
    key = headers()
    post = client.post("/v1/posts", json=BODY, headers=key).json()
    correction = {
        "case_id": post["case_id"],
        "is_correct": False,
        "corrected_category": "harassment",
        "corrected_action": "ALLOW",
        "comment": "Reviewed",
    }
    assert_problem(
        client.post("/v1/feedback", json=correction, headers=key), 403, "forbidden"
    )
    assert_problem(
        client.post("/v1/feedback", json=correction, headers=MODERATOR),
        400,
        "invalid-idempotency-key",
    )
    key.update(MODERATOR)
    first = client.post("/v1/feedback", json=correction, headers=key)
    assert first.status_code == 201, first.text
    assert first.json()["created_at"].endswith("Z")
    assert (
        client.post("/v1/feedback", json=correction, headers=key).json() == first.json()
    )
    with Session(engine) as db:
        feedback = db.scalars(select(FeedbackRow)).one()
        assert feedback.corrected_label == "harassment"
        assert feedback.public_id == UUID(first.json()["feedback_id"])
        assert feedback.public_id.version == 4
        outbox = db.scalars(select(OutboxRow)).one()
        assert outbox.event_type == "FeedbackRecorded"
        assert outbox.payload == correction | first.json()
        assert outbox.published_at is None
    case = client.get(f"/v1/cases/{post['case_id']}", headers=MODERATOR).json()
    assert case["feedback"][0]["feedback_id"] == first.json()["feedback_id"]


def test_feedback_rollback_on_outbox_failure(client, engine, monkeypatch):
    post = client.post("/v1/posts", json=BODY, headers=headers()).json()

    def fail(self, record):
        raise RuntimeError("outbox unavailable")

    monkeypatch.setattr(SqlOutbox, "enqueue", fail)
    with pytest.raises(RuntimeError, match="outbox unavailable"):
        client.post(
            "/v1/feedback",
            json={"case_id": post["case_id"], "is_correct": True},
            headers=headers(MODERATOR),
        )
    with Session(engine) as db:
        assert db.scalar(select(FeedbackRow)) is None
        assert db.scalars(select(IdempotencyKeyRow.route)).all() == ["/v1/posts"]


def test_upload_stores_bytes_under_generated_name(client, tmp_path):
    data = b"\x00\xfftest\r\nimage\n"
    files = {"file": ("../photo.jpg", data, "image/jpeg")}
    assert_problem(client.post("/v1/uploads", files=files), 401, "not-authenticated")
    response = client.post("/v1/uploads", files=files, headers=USER)
    assert response.status_code == 201
    uploaded = response.json()
    assert (tmp_path / str(UUID(uploaded["storage_key"]))).read_bytes() == data
    assert uploaded["sha256"] == sha256(data).hexdigest()
    assert uploaded["expires_at"].endswith("Z")
    assert_problem(
        client.post("/v1/uploads", headers=USER, json={}), 415, "unsupported-media-type"
    )


def test_upload_rejects_invalid_files_before_storage(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "moderation.infrastructure.api.routers.uploads.MAX_UPLOAD_BYTES", 4
    )
    image = ("file", ("test.png", b"1234", "image/png"))
    for files, status in [
        ([image, image], 400),
        ({"file": ("empty.png", b"", "image/png")}, 400),
        ({"file": ("notes.txt", b"text", "text/plain")}, 415),
        ({"file": ("big.png", b"12345", "image/png")}, 413),
    ]:
        response = client.post("/v1/uploads", files=files, headers=USER)
        assert response.status_code == status
        assert response.headers["content-type"] == "application/problem+json"
    assert not list(tmp_path.iterdir())
    assert client.post("/v1/uploads", files=[image], headers=USER).status_code == 201


def test_closed_and_unknown_feedback_roll_back_key(client, engine):
    post = client.post("/v1/posts", json=BODY, headers=headers()).json()
    with Session(engine) as db, db.begin():
        db.get(ModerationCaseRow, UUID(post["case_id"])).status = "CLOSED"
    key = headers(MODERATOR)
    for case_id, status, kind in (
        (str(uuid4()), 404, "not-found"),
        (post["case_id"], 409, "invalid-transition"),
    ):
        response = client.post(
            "/v1/feedback",
            json={"case_id": case_id, "is_correct": True},
            headers=key,
        )
        assert_problem(response, status, kind)
    with Session(engine) as db:
        assert db.scalar(select(OutboxRow)) is None
        assert db.scalar(select(FeedbackRow)) is None
        assert db.scalars(select(IdempotencyKeyRow.route)).all() == ["/v1/posts"]


def test_framework_errors_use_problem_details(client):
    assert_problem(client.get("/v1/unknown", headers=USER), 404, "not-found")
    assert_problem(client.get("/v1/posts", headers=USER), 405, "method-not-allowed")


def test_policy_validated_once_per_startup(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    path = tmp_path / "custom.json"
    monkeypatch.setenv("POLICY_PATH", str(path))
    policy = json.loads(
        (Path(__file__).parents[2] / "contracts/policy.v1.json").read_text()
    )
    policy["version"] = "policy.test"
    path.write_text(json.dumps(policy))
    with TestClient(app):
        assert deps.get_policy_loader().load().version == "policy.test"
        policy["rules"].pop()
        path.write_text(json.dumps(policy))
        assert len(deps.get_policy_loader().load().rules) == 4
    with pytest.raises(ValueError, match="every violation category"):
        with TestClient(app):
            pytest.fail("Invalid policy must prevent startup")
