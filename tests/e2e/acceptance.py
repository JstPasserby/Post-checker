"""Explicit targets only. Routine pytest discovery never starts Docker."""

import json
import math
import subprocess
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter, sleep
from uuid import UUID, uuid4

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[2]
IMAGE = (ROOT / "frontend/sample.png").read_bytes()
CATEGORIES = json.loads((ROOT / "contracts/categories.v1.json").read_text())[
    "categories"
]
VERSION = "bundle-2026-12-18-b"
CAPTION = "Acceptance sample of a lake at sunset."


def validated(response, status, model, ml=False):
    assert response.status_code == status
    body = response.json()
    spec = "ml" if ml else "moderation"
    schemas = json.loads((ROOT / f"dist/openapi.{spec}.json").read_text())["components"]
    jsonschema.Draft202012Validator(
        {"components": schemas, "$ref": f"#/components/schemas/{model}"}
    ).validate(body)
    return body


def uploaded(stack):
    response = stack.request(
        "/v1/uploads", files={"file": ("lake.png", IMAGE, "image/png")}
    )
    ref = validated(response, 201, "UploadResponse")
    assert ref["sha256"] == sha256(IMAGE).hexdigest()
    return {
        "image_ref": {k: ref[k] for k in ("storage_key", "sha256")},
        "caption": CAPTION,
    }


def submit(stack, body, key):
    response = stack.request("/v1/posts", key=key, json=body)
    if stack.real and response.status_code == 504:
        print("Real assessment hit the deadline, retrying the same key once")
        response = stack.request("/v1/posts", key=key, json=body)
    post = validated(response, 201, "PostResponse")
    assert UUID(post["case_id"]).version == 4 and post["status"] == "DECIDED"
    return post


def detail(stack, post):
    for delay in (0, 0.1, 0.3, 0.6):
        sleep(delay)
        response = stack.request("/v1/cases/" + post["case_id"])
        if response.status_code != 404:
            break
    case = validated(response, 200, "CaseResponse")
    assert case["case_id"] == post["case_id"] and case["decision"] == post["decision"]
    signals = case["assessment"]["signals"]
    assert sorted(s["category"] for s in signals) == sorted(CATEGORIES)
    assert all(0 <= s["score"] <= 1 for s in signals)
    return case


def problem(response, status):
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/problem+json")
    assert set(response.json()) == {"status", "type", "title", "detail", "instance"}
    assert response.json()["status"] == status


def test_frontend_and_services(stack):
    for ml in [False, True]:
        assert stack.request("/v1/ready", ml=ml, role=None).json() == {
            "status": "ready"
        }
        assert stack.request("/metrics", ml=ml, role=None).status_code == 401
    ui = stack.urls["frontend"]
    assert stack.http.get(ui + "/_stcore/health").text == "ok"
    assert "streamlit" in stack.http.get(ui).text.lower()


def test_invalid_post(stack):
    problem(stack.request("/v1/posts", json={}, key=str(uuid4())), 422)
    problem(stack.request("/v1/cases", role=None), 401)


def test_submit_retrieve_replay(stack):
    body, key = uploaded(stack), str(uuid4())
    post = submit(stack, body, key)
    case = detail(stack, post)
    assert post == submit(stack, body, key)
    problem(
        stack.request("/v1/posts", key=key, json=body | {"caption": "changed"}), 409
    )
    rows = validated(stack.request("/v1/cases"), 200, "CaseListResponse")["items"]
    assert [row["case_id"] for row in rows].count(post["case_id"]) == 1
    assessment = case["assessment"]
    if stack.real:
        assert assessment["model_bundle_version"] == VERSION
    tag = "fusion-" + VERSION if stack.real else "stub-v1"
    assert {s["model_version"] for s in assessment["signals"]} == {tag}
    print(f"\nVerified four signals from {tag}")
    if not stack.real:
        changed = submit(stack, body | {"caption": "Another caption."}, str(uuid4()))
        assert detail(stack, changed)["assessment"]["signals"] != assessment["signals"]


def test_feedback_to_promotion(stack):
    if stack.real:
        pytest.skip("The real demo registry is read-only")
    post = submit(stack, uploaded(stack), str(uuid4()))
    body = {"case_id": post["case_id"], "is_correct": False, "comment": "review sample"}
    key = str(uuid4())
    problem(stack.request("/v1/feedback", key=key, json=body), 403)

    def feedback():
        return validated(
            stack.request("/v1/feedback", key=key, json=body, role="moderator"),
            201,
            "FeedbackResponse",
        )

    receipt = feedback()
    assert UUID(receipt["feedback_id"]).version == 4 and feedback() == receipt
    assert [r["feedback_id"] for r in detail(stack, post)["feedback"]] == [
        receipt["feedback_id"]
    ]

    def job(service, module):
        output = stack.compose("exec", "-T", service, "python", "-m", module)
        return json.loads(output.splitlines()[-1])

    publisher = "moderation.infrastructure.export.job"
    assert job("moderation-api", publisher)["sent"] == 1
    assert job("moderation-api", publisher)["sent"] == 0
    report = job("ml-service", "ml_lifecycle.infrastructure.worker.drift_monitor")
    assert report["sample_size"] == 1 and report["value"] == 1 and report["breached"]
    version = report["candidate"]
    candidates = validated(
        stack.request("/v1/models?stage=CANDIDATE", ml=True),
        200,
        "ModelListResponse",
        True,
    )
    (candidate,) = candidates["items"]
    assert (
        candidate["version"] == version
        and candidate["training_run_id"] == report["training_run_id"]
    )
    path = f"/v1/models/{version}/promote"
    reason = {"reason": "Acceptance review marker"}
    problem(stack.request(path, ml=True, json=reason), 403)
    promoted = validated(
        stack.request(path, ml=True, role="admin", json=reason),
        200,
        "PromoteResponse",
        True,
    )
    assert promoted["stage"] == "CHAMPION"
    result = stack.request("/v1/assess", json=uploaded(stack), ml=True, role=None)
    assert result.status_code == 200
    jsonschema.validate(
        result.json(),
        json.loads((ROOT / "contracts/assess.v1.schema.json").read_text()),
    )
    assert result.json()["model_bundle_version"] == version
    logs = stack.compose("logs", "--no-color", "ml-service")
    assert "feedback_ingested" in logs and "model_promoted" in logs
    assert reason["reason"] not in logs


def test_service_outage_and_recovery(stack):
    if stack.real:
        pytest.skip("Fault injection is stub-only")
    body, key = uploaded(stack), str(uuid4())
    stack.compose("stop", "-t", "3", "ml-service")
    try:
        response = stack.request("/v1/posts", json=body, key=key)
        problem(response, 503)
        assert response.json()["type"] == "ml-unavailable"
        failed = stack.request("/v1/cases?status=FAILED_ASSESSMENT").json()["items"]
        assert len(failed) == 1
    finally:
        stack.compose(
            "up", "--no-build", "--wait", "--wait-timeout", "180", "ml-service"
        )
    stack.refresh_ports()
    recovered = submit(stack, body, key)
    assert recovered["case_id"] == failed[0]["case_id"]
    assert detail(stack, recovered)["status"] == "DECIDED"


def test_warm_posts(stack):
    body = uploaded(stack)
    submit(stack, body, str(uuid4()))
    samples = []
    errors = 0
    for _ in range(5 if stack.real else 10):
        started = perf_counter()
        response = stack.request("/v1/posts", json=body, key=str(uuid4()))
        samples.append(round(1000 * (perf_counter() - started), 2))
        if response.status_code != 201:
            errors += 1
        else:
            assert response.json()["status"] == "DECIDED"
    p95 = sorted(samples)[math.ceil(0.95 * len(samples)) - 1]
    print(f"\nPOST ms {samples} median={median(samples):.2f} p95={p95} errors={errors}")
    ids = stack.compose("ps", "-q").splitlines()
    assert ids
    subprocess.run(
        [
            "docker",
            "stats",
            "--no-stream",
            "--format",
            "{{.Name}} {{.MemUsage}} {{.CPUPerc}}",
            *ids,
        ],
        check=True,
    )
    assert errors == 0


def test_observability(stack):
    for ml in (True, False):
        result = stack.request("/metrics", ml=ml)
        assert result.status_code == 200
        assert "post_checker_http_requests_total" in result.text
        metric = "assessments" if ml else "decisions"
        assert "post_checker_" + metric + "_total" in result.text
    logs = stack.compose("logs", "--no-log-prefix", "moderation-api", "ml-service")
    assert CAPTION not in logs and all(
        token not in logs for token in stack.keys.values()
    )
    events = [
        json.loads(line)
        for line in logs.splitlines()
        if line.startswith('{"timestamp"')
    ]
    assert any(event["event"] == "ModerationDecided" for event in events)
    assert any(
        event.get("path") == "/v1/assess" and event["status"] == 200 for event in events
    )
    assert any(
        event.get("status") == 422 and event["severity"] == "WARNING"
        for event in events
    )
