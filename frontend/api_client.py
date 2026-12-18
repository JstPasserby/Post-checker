"""Dashboard HTTP boundary. All credentials stay in the Streamlit process."""

import os
from dataclasses import dataclass, field
from hashlib import sha256
from time import perf_counter, sleep
from uuid import UUID, uuid4

import httpx

VERSION = "bundle-2026-12-18-b"


class APIError(Exception):
    """Safe, actionable text for display. Never render request headers or raw errors."""


class NotFound(APIError):
    """The requested record is not visible."""


class DeadlineExceeded(APIError):
    """HTTP 504 from synchronous assessment."""


class Client:
    def __init__(self, transport=None):
        self.moderation = os.getenv(
            "MODERATION_API_URL", "http://127.0.0.1:8000"
        ).rstrip("/")
        self.ml = os.getenv("ML_API_URL", "http://127.0.0.1:8001").rstrip("/")
        self.user = os.getenv("DASHBOARD_USER_KEY")
        self.moderator = os.getenv("DASHBOARD_MODERATOR_KEY")
        self.http = httpx.Client(
            timeout=httpx.Timeout(20, connect=3), transport=transport, trust_env=False
        )

    def close(self):
        self.http.close()

    def request(self, path, *, ml=False, public=False, key=None, **kwargs):
        base = self.ml if ml else self.moderation
        service = "ML service" if ml else "moderation API"
        headers = {}
        if not public:
            token = self.moderator if path == "/feedback" else self.user
            if not token:
                raise APIError(
                    "Missing dashboard credentials. Check the server environment."
                )
            headers["Authorization"] = f"Bearer {token}"
        if key:
            headers["Idempotency-Key"] = key
        method = "POST" if "json" in kwargs or "files" in kwargs else "GET"
        try:
            response = self.http.request(
                method, base + "/v1" + path, headers=headers, **kwargs
            )
        except httpx.TimeoutException:
            raise APIError(
                f"The {service} timed out. Wait for readiness and retry."
            ) from None
        except (httpx.HTTPError, httpx.InvalidURL):
            raise APIError(
                f"Cannot reach the {service}. Check its URL and start the demo."
            ) from None
        if not response.is_success:
            messages = {
                400: "Check the uploaded image and caption.",
                401: "Check the configured dashboard key.",
                403: "The configured key lacks the required role.",
                404: "This record could not be found. Refresh the page.",
                409: "The case or request changed. Refresh before retrying.",
                413: "Choose a smaller image (10 MiB maximum).",
                415: "Choose a JPEG or PNG image.",
                422: "Check the submitted fields and try again.",
                502: "Check the image format and model configuration.",
                503: "Inference unavailable. Check weights and demo logs.",
                504: "Assessment timed out. Wait for the model to warm up and retry.",
            }
            detail = messages.get(
                response.status_code, "Check the service logs and try again."
            )
            error = {404: NotFound, 504: DeadlineExceeded}.get(
                response.status_code, APIError
            )
            raise error(f"HTTP {response.status_code} · {detail}")
        try:
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError
            return payload
        except ValueError:
            raise APIError(f"The {service} returned an unreadable response.") from None

    def ready(self, ml=False):
        return (
            self.request("/ready", ml=ml, public=True, timeout=2.5).get("status")
            == "ready"
        )

    def case(self, case_id):
        return self.request(f"/cases/{UUID(str(case_id))}")

    def created_case(self, case_id):
        # A 201 may reach the client just before the request transaction commits.
        # Retry only the detail read for this new ID. Ordinary 404s stay immediate.
        for delay in (0.1, 0.3, 0.6):
            try:
                return self.case(case_id)
            except NotFound:
                sleep(delay)
        return self.case(case_id)

    def recent(self, limit=20):
        # The API orders UUIDs. Sort by creation before fetching details.
        summaries = []
        params = {"limit": 200}
        for _ in range(5):
            page = self.request("/cases", params=params)
            summaries.extend(page["items"])
            if not page["next_cursor"]:
                break
            params = {"limit": 200, "cursor": page["next_cursor"]}
        summaries.sort(key=lambda item: item["created_at"], reverse=True)
        return [row | self.case(row["case_id"]) for row in summaries[:limit]], bool(
            page["next_cursor"]
        )


def signal_mode(case):
    assessment = case.get("assessment") or {}
    tags = {s.get("model_version") for s in assessment.get("signals", [])}
    version = assessment.get("model_bundle_version")
    if tags == {"stub-v1"}:
        return "stub"
    if version and tags and tags <= {f"image-{version}", f"fusion-{version}"}:
        return "real"
    return "unknown"


@dataclass
class Submission:
    """One logical create, including retries after ambiguous network failures."""

    digest: str
    caption: str
    key: str = field(default_factory=lambda: str(uuid4()))
    image_ref: dict | None = None
    post: dict | None = None
    result: dict | None = None
    seconds: float | None = None

    def analyze(self, api, data, mime):
        if self.result is not None:
            return self.result
        started = perf_counter()
        if not self.image_ref:
            upload = api.request(
                "/uploads", files={"file": ("post." + mime.split("/")[1], data, mime)}
            )
            if (
                upload["sha256"] != self.digest
                or self.digest != sha256(data).hexdigest()
            ):
                raise APIError("Image checksum mismatch. Clear the form and retry.")
            self.image_ref = {k: upload[k] for k in ("storage_key", "sha256")}
        if not self.post:
            body = {"image_ref": self.image_ref, "caption": self.caption}
            try:
                self.post = api.request("/posts", key=self.key, json=body)
            except DeadlineExceeded:
                # The API resumes FAILED_ASSESSMENT using this exact key and payload.
                self.post = api.request("/posts", key=self.key, json=body)
        case = api.created_case(self.post["case_id"])
        self.seconds = perf_counter() - started
        self.result = case
        return case
