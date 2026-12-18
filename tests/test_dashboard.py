"""Exercise the dashboard's HTTP boundary without installing Streamlit in API CI."""

import json
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def dashboard(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    monkeypatch.setenv("DASHBOARD_USER_KEY", "test-user")
    monkeypatch.setenv("DASHBOARD_MODERATOR_KEY", "test-reviewer")
    from frontend import api_client

    return api_client


def test_post_retries_same_case_and_reuses_result(dashboard):
    original = (ROOT / "frontend/sample.png").read_bytes()
    attempt = dashboard.Submission(sha256(original).hexdigest(), "Lake")
    ref = {"storage_key": "example.png", "sha256": attempt.digest}
    case_id = str(uuid4())
    calls = []

    def respond(request):
        calls.append(request.url.path)
        assert request.headers["authorization"] == "Bearer test-user"
        if request.url.path == "/v1/uploads":
            assert b'name="file"' in request.content and original in request.content
            return httpx.Response(201, json=ref | {"expires_at": "unused"})
        if request.url.path == "/v1/posts":
            assert str(UUID(request.headers["idempotency-key"])) == attempt.key
            assert json.loads(request.content) == {"image_ref": ref, "caption": "Lake"}
            if calls.count("/v1/posts") == 1:
                return httpx.Response(504)
            return httpx.Response(201, json={"case_id": case_id})
        assert request.url.path == f"/v1/cases/{case_id}"
        return httpx.Response(200, json={"case_id": case_id, "status": "DECIDED"})

    api = dashboard.Client(httpx.MockTransport(respond))
    try:
        for _ in range(2):
            assert attempt.analyze(api, original, "image/png")["case_id"] == case_id
        assert calls == [
            "/v1/uploads",
            "/v1/posts",
            "/v1/posts",
            f"/v1/cases/{case_id}",
        ]
    finally:
        api.close()


def test_feedback_uses_moderator_and_redacts_error(dashboard):
    key = str(uuid4())

    def respond(request):
        assert request.headers["authorization"] == "Bearer test-reviewer"
        assert request.headers["idempotency-key"] == key
        return httpx.Response(403, json={"detail": "test-reviewer"})

    api = dashboard.Client(httpx.MockTransport(respond))
    try:
        with pytest.raises(dashboard.APIError, match="403") as error:
            api.request("/feedback", json={}, key=key)
        assert "test-reviewer" not in str(error.value)
    finally:
        api.close()


def test_offline_readiness_is_public(dashboard):
    def offline(request):
        assert "authorization" not in request.headers
        raise httpx.ConnectError("internal address")

    api = dashboard.Client(httpx.MockTransport(offline))
    try:
        with pytest.raises(dashboard.APIError, match="Cannot reach") as error:
            api.ready()
        assert "internal address" not in str(error.value)
    finally:
        api.close()


@pytest.mark.parametrize(
    "tag,mode",
    [
        ("stub-v1", "stub"),
        ("fusion-bundle-2026-12-18-b", "real"),
        ("fusion-bundle-2026-12-18-a", "unknown"),
        ("unrecognized", "unknown"),
    ],
)
def test_inference_label_uses_component_tags(dashboard, tag, mode):
    assessment = {
        "model_bundle_version": dashboard.VERSION,
        "signals": [{"model_version": tag}],
    }
    assert dashboard.signal_mode({"assessment": assessment}) == mode


def test_dashboard_experiments_keep_evaluation_splits_separate():
    data = json.loads((ROOT / "frontend/experiments.json").read_text())
    assert sum(data["sizes"].values()) == data["rows"]
    results = data["results"]
    assert len(results["Validation"]) == 3
    assert list(results["Original T8"]) == ["Original T8 BERT"]
    assert set(results["Held-out test"]) == {
        "TF-IDF + Logistic Regression",
        "Fresh two-layer BERT",
    }
    for models in results.values():
        for model in models.values():
            assert set(model) == {"optimized", "default"}
            for scores in model.values():
                assert set(scores["per_category"]) == set(data["classes"])


def test_created_case_visibility_retry_only_repeats_get(dashboard, monkeypatch):
    case_id = str(uuid4())
    calls = []
    delays = []
    monkeypatch.setattr(dashboard, "sleep", delays.append)

    def respond(request):
        calls.append(request.method)
        if request.method == "POST":
            return httpx.Response(201, json={"case_id": case_id})
        assert request.url.path == f"/v1/cases/{case_id}"
        if calls.count("GET") < 3:
            return httpx.Response(404)
        return httpx.Response(200, json={"case_id": case_id, "status": "DECIDED"})

    api = dashboard.Client(httpx.MockTransport(respond))
    attempt = dashboard.Submission(
        "abc", "Lake", image_ref={"sha256": "abc", "storage_key": "lake.png"}
    )
    try:
        assert attempt.analyze(api, b"", "image/png")["case_id"] == case_id
        assert calls == ["POST", "GET", "GET", "GET"]
        assert delays == [0.1, 0.3]
    finally:
        api.close()


def test_created_case_retry_is_bounded(dashboard, monkeypatch):
    delays = []
    monkeypatch.setattr(dashboard, "sleep", delays.append)
    api = dashboard.Client(httpx.MockTransport(lambda request: httpx.Response(404)))
    try:
        with pytest.raises(dashboard.NotFound):
            api.case(uuid4())
        assert delays == []
        with pytest.raises(dashboard.NotFound):
            api.created_case(uuid4())
        assert delays == [0.1, 0.3, 0.6]
    finally:
        api.close()
