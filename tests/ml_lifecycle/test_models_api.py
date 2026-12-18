from dataclasses import asdict
from uuid import uuid4

import jsonschema
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from ml_lifecycle.domain.errors import DomainError
from ml_lifecycle.infrastructure.persistence.models import ModelVersionRow
from ml_lifecycle.infrastructure.worker.drift_monitor import run_once
from ml_lifecycle.infrastructure.worker.trainer import stub_metrics
from shared.contracts import load_contract
from shared.persistence import utc_now

ADMIN = {"Authorization": "Bearer owner"}
USER = {"Authorization": "Bearer client"}
REASON = {"reason": "Approved after review"}
ASSESS = {"image_ref": {"storage_key": "img", "sha256": "a" * 64}, "caption": "Post"}
A, B, C = [f"bundle-2026-01-01-{suffix}" for suffix in "abc"]


@pytest.fixture
def client(ingest_client, monkeypatch):
    # A stub run can reuse a local bundle name in this isolated registry.
    monkeypatch.setenv("USE_STUB", "1")
    monkeypatch.setenv(
        "API_KEYS", "publisher:service,client:user,reviewer:moderator,owner:admin"
    )
    return ingest_client


def seed(engine, *stages):
    with Session(engine) as session, session.begin():
        for version, stage in zip((A, B, C), stages):
            session.add(
                ModelVersionRow(
                    version=version,
                    stage=stage,
                    artifact_path=f"s3://stub/{version}",
                    metrics=asdict(stub_metrics(uuid4())),
                    promoted_at=utc_now() if stage == "CHAMPION" else None,
                )
            )


def assert_problem(response, status, kind):
    assert response.status_code == status, response.text
    assert response.headers["content-type"] == "application/problem+json"
    problem = response.json()
    assert set(problem) == {"type", "title", "status", "detail", "instance"}
    assert problem["type"] == kind and problem["status"] == status
    assert problem["instance"] == response.request.url.path
    assert problem["title"] and problem["detail"]


@pytest.mark.parametrize("token", ["client", "reviewer", "publisher", "owner"])
def test_authenticated_reads_with_exclusive_cursor(client, ml_engine, token):
    seed(ml_engine, "CANDIDATE", "REJECTED", "CANDIDATE")
    headers = {"Authorization": f"Bearer {token}"}
    response = client.get("/v1/models", headers=headers)
    assert [x["version"] for x in response.json()["items"]] == [A, B, C]
    params = {"stage": "CANDIDATE", "limit": 1}
    page = client.get("/v1/models", headers=headers, params=params).json()
    assert page["items"][0]["version"] == A
    assert page["next_cursor"] == A
    params["cursor"] = page["next_cursor"]
    page = client.get("/v1/models", headers=headers, params=params).json()
    assert page["items"][0]["version"] == C and page["next_cursor"] is None
    assert client.get("/v1/model-info", headers=headers).status_code == 200


def test_promotion_changes_only_assessment_bundle(client, ml_engine, caplog):
    seed(ml_engine, "CANDIDATE", "CANDIDATE")
    categories = load_contract("categories.v1.json")["categories"]
    assert client.get("/v1/model-info", headers=USER).json() == {
        "champion": None,
        "degraded": True,
        "categories": categories,
    }
    before = client.post("/v1/assess", json=ASSESS).json()
    assert before["model_bundle_version"] == "bundle-2025-01-01-a"
    assert "No champion" in caplog.text
    for version, old in [(A, None), (B, A)]:
        response = client.post(
            f"/v1/models/{version}/promote", headers=ADMIN, json=REASON
        )
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["previous_champion"] == old
        assert data["stage"] == "CHAMPION" and data["version"] == version
        assert data["promoted_at"].endswith("Z")
        info = client.get("/v1/model-info", headers=USER).json()
        assert info["champion"]["version"] == version
        assert info["champion"]["promoted_at"] == data["promoted_at"]
        assert info["categories"] == categories and not info["degraded"]
        after = client.post("/v1/assess", json=ASSESS).json()
        jsonschema.validate(after, load_contract("assess.v1.schema.json"))
        assert after["model_bundle_version"] == version
        assert after["signals"] == before["signals"]
    with Session(ml_engine) as session:
        assert session.get(ModelVersionRow, A).stage == "RETIRED"
        assert session.get(ModelVersionRow, B).stage == "CHAMPION"


@pytest.mark.parametrize("operation", ["promote", "retire"])
def test_admin_only_and_unknown_model(client, operation):
    path = f"/v1/models/{A}/{operation}"
    for headers in ({}, {"Authorization": "Bearer unknown"}):
        assert_problem(
            client.post(path, headers=headers, json=REASON), 401, "not-authenticated"
        )
    for token in ["publisher", "reviewer", "client"]:
        response = client.post(
            path, headers={"Authorization": f"Bearer {token}"}, json=REASON
        )
        assert_problem(response, 403, "forbidden")
    assert_problem(client.post(path, headers=ADMIN, json=REASON), 404, "not-found")


def test_read_auth_and_validation(client):
    for path in ["/v1/models", "/v1/model-info"]:
        assert_problem(client.get(path), 401, "not-authenticated")
    for query in ["limit=0", "limit=201", "stage=invalid", "cursor=invalid"]:
        assert_problem(
            client.get(f"/v1/models?{query}", headers=USER), 422, "schema-violation"
        )
    for body in [{}, {"reason": "  "}, REASON | {"extra": 1}]:
        response = client.post(f"/v1/models/{A}/promote", headers=ADMIN, json=body)
        assert_problem(response, 422, "schema-violation")


def test_stage_conflicts_and_protected_champion(client, ml_engine):
    seed(ml_engine, "CHAMPION", "REJECTED", "RETIRED")
    for version in (A, B, C):
        for action in ("promote", "retire"):
            response = client.post(
                f"/v1/models/{version}/{action}", headers=ADMIN, json=REASON
            )
            assert_problem(response, 409, "invalid-transition")
    assert client.get("/v1/model-info", headers=USER).json()["champion"]["version"] == A


def test_retire_only_if_another_champion_exists(client, ml_engine):
    seed(ml_engine, "CHAMPION", "CHAMPION", "CANDIDATE")
    response = client.post(f"/v1/models/{A}/retire", headers=ADMIN)
    assert response.status_code == 200 and response.json()["stage"] == "RETIRED"
    for version in (B, C):
        response = client.post(f"/v1/models/{version}/retire", headers=ADMIN)
        assert_problem(response, 409, "invalid-transition")
    assert client.get("/v1/model-info", headers=USER).json()["champion"]["version"] == B


def test_failed_smoke_check_preserves_registry(client, ml_engine, monkeypatch):
    seed(ml_engine, "CHAMPION", "CANDIDATE")

    def fail(model):
        raise DomainError("Invalid bundle")

    monkeypatch.setattr(
        "ml_lifecycle.infrastructure.api.routers.models.run_smoke_tests", fail
    )
    response = client.post(f"/v1/models/{B}/promote", headers=ADMIN, json=REASON)
    assert_problem(response, 409, "invalid-transition")
    with Session(ml_engine) as session:
        assert session.scalars(
            select(ModelVersionRow.stage).order_by(ModelVersionRow.version)
        ).all() == ["CHAMPION", "CANDIDATE"]


def test_ingested_feedback_reaches_assessment_after_admin_promotion(
    client, ml_engine, feedback_batch
):
    ingest = client.post(
        "/v1/ingest/feedback",
        headers={"Authorization": "Bearer publisher"},
        json=feedback_batch,
    )
    assert ingest.json()["accepted"] == 1
    with Session(ml_engine) as session:
        result = run_once(session)
    version = result["candidate"]
    candidates = client.get("/v1/models?stage=CANDIDATE", headers=USER).json()
    (candidate,) = candidates["items"]
    assert candidate["version"] == version
    assert candidate["training_run_id"] == result["training_run_id"]
    assert client.get("/v1/model-info", headers=USER).json()["champion"] is None

    response = client.post(f"/v1/models/{version}/promote", headers=ADMIN, json=REASON)
    assert response.status_code == 200
    assessment = client.post("/v1/assess", json=ASSESS).json()
    assert assessment["model_bundle_version"] == version
