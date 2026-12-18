"""Process-local HTTP telemetry. Only route templates and bounded labels are used."""

import json
import logging
import sys
from collections import Counter
from contextvars import ContextVar
from datetime import datetime, timezone
from threading import Lock
from time import perf_counter
from uuid import uuid4

from fastapi import Depends, Response

_request = ContextVar("request_id", default=None)
logger = logging.getLogger("post_checker.events")
logger.setLevel(logging.INFO)
logger.propagate = False
if not logger.handlers:
    logger.addHandler(logging.StreamHandler(sys.stdout))


def _redact_server_exception(record):
    # Uvicorn would otherwise print request data embedded in exception messages
    # (including SQL parameters). Preserve the failure class for diagnosis.
    if record.exc_info:
        record.msg = "Unhandled server error (%s)"
        record.args = (record.exc_info[0].__name__,)
        record.exc_info = record.exc_text = None
    return True


class Telemetry:
    def __init__(self, service):
        self.service = service
        self._lock = Lock()
        self._counts = Counter()

    def event(self, event, severity="INFO", **fields):
        record = dict(
            timestamp=datetime.now(timezone.utc).isoformat(),
            severity=severity,
            service=self.service,
            event=event,
            request_id=_request.get(),
            **fields,
        )
        logger.log(
            getattr(logging, severity), json.dumps(record, separators=(",", ":"))
        )

    def increment(self, metric, amount=1, **labels):
        key = (metric, tuple(labels.items()))
        with self._lock:
            self._counts[key] += amount

    def render(self):
        with self._lock:
            values = self._counts.copy()
        lines = []
        previous = None
        for (name, labels), value in sorted(values.items()):
            if previous != name:
                lines.append(f"# TYPE post_checker_{name} counter")
                previous = name
            tags = ",".join(
                f'{k}="{v}"' for k, v in (("service", self.service), *labels)
            )
            lines.append(f"post_checker_{name}{{{tags}}} {value}")
        return Response("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")

    def install(self, app, authenticate):
        logging.getLogger("uvicorn.error").addFilter(_redact_server_exception)
        app.add_middleware(RequestLog, telemetry=self)
        app.add_api_route(
            "/metrics",
            self.render,
            dependencies=[Depends(authenticate)],
            include_in_schema=False,
        )

    def observe(self, scope, status, duration):
        path = getattr(scope.get("route"), "path", "unmatched")
        method = scope["method"]
        if method not in ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"):
            method = "OTHER"
        labels = dict(method=method, path=path)
        self.increment("http_requests_total", status=status, **labels)
        self.increment("http_request_duration_seconds_total", duration, **labels)
        if status >= 400:
            self.increment("http_errors_total", **labels)
        if path == "/v1/assess" and method == "POST":
            self.increment("assessments_total")
            self.increment("assessment_duration_seconds_total", duration)
            if status >= 400:
                self.increment("assessment_errors_total")
        level = "ERROR" if status >= 500 else "WARNING" if status >= 400 else "INFO"
        self.event(
            "http",
            level,
            **labels,
            status=status,
            duration_ms=round(duration * 1000, 3),
        )


class RequestLog:
    def __init__(self, app, telemetry):
        self.app = app
        self.telemetry = telemetry

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        identifier = uuid4().hex
        token = _request.set(identifier)
        started = perf_counter()
        status = 500

        async def send_response(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message["headers"].append((b"x-request-id", identifier.encode()))
            await send(message)

        try:
            await self.app(scope, receive, send_response)
        finally:
            self.telemetry.observe(scope, status, perf_counter() - started)
            _request.reset(token)


moderation = Telemetry("moderation-api")
ml = Telemetry("ml-service")
for metric in (
    "assessments_total",
    "assessment_duration_seconds_total",
    "assessment_errors_total",
    "model_load_failures_total",
):
    ml.increment(metric, 0)
