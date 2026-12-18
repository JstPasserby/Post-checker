"""Compose lifecycle for the opt-in HTTP acceptance suite."""

import os
import secrets
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]


def pytest_addoption(parser):
    parser.addoption(
        "--real", action="store_true", help="Use the isolated T8 real demo"
    )


class Stack:
    def __init__(self, real, uploads):
        self.real = real
        self.project = "pc-test-" + uuid4().hex[:12]
        self.keys = {
            role: secrets.token_hex(24)
            for role in ("user", "moderator", "admin", "service")
        }
        self.env = dict(
            os.environ,
            DEMO_USER_KEY=self.keys["user"],
            DEMO_MODERATOR_KEY=self.keys["moderator"],
            DEMO_DB_PASSWORD=secrets.token_hex(24),
            E2E_ADMIN=self.keys["admin"],
            E2E_PUBLISHER=self.keys["service"],
            E2E_UPLOADS=uploads,
            E2E_STUB="0" if real else "1",
            E2E_COMMAND="python /app/demo_ml.py"
            if real
            else (
                "uvicorn --no-access-log ml_lifecycle.infrastructure.api.main:app "
                "--host 0.0.0.0 --port 8001"
            ),
        )
        self.files = ["docker-compose.demo.yml"]
        if real:
            self.files.append("docker-compose.real.yml")
        self.files.append("tests/e2e/compose.yml")

    def compose(self, *args, stdin=None):
        cmd = ["docker", "compose", "--env-file", os.devnull, "-p", self.project]
        for path in self.files:
            cmd.extend(["-f", path])
        return subprocess.run(
            [*cmd, *args],
            input=stdin,
            cwd=ROOT,
            env=self.env,
            check=True,
            text=True,
            stdout=subprocess.PIPE,
            timeout=600,
        ).stdout.strip()

    def start(self):
        self.compose("config", "-q")
        self.compose("build", "ml-service", "frontend")
        started = perf_counter()
        self.compose("up", "--no-build", "--wait", "--wait-timeout", "300")
        print(f"\nContainers to ready: {perf_counter() - started:.2f}s")
        if self.real:
            print(
                self.compose(
                    "exec",
                    "-T",
                    "moderation-api",
                    "python",
                    "-",
                    stdin=(ROOT / "scripts/demo_probe.py").read_text(),
                )
            )
        self.refresh_ports()

    def refresh_ports(self):
        # Docker may allocate a different host port after an outage.
        self.urls = {}
        for service, port in [
            ("moderation-api", 8000),
            ("ml-service", 8001),
            ("frontend", 8501),
        ]:
            address = self.compose("port", service, str(port))
            assert address.startswith("127.0.0.1:")
            self.urls[service] = "http://" + address

    def request(self, path, *, role="user", ml=False, key=None, **kwargs):
        headers = {}
        if role:
            headers["Authorization"] = "Bearer " + self.keys[role]
        if key:
            headers["Idempotency-Key"] = key
        method = "POST" if "files" in kwargs or "json" in kwargs else "GET"
        base = self.urls["ml-service" if ml else "moderation-api"]
        return self.http.request(method, base + path, headers=headers, **kwargs)


@pytest.fixture(scope="session")
def stack(request):
    real = request.config.getoption("--real")
    if real:
        from scripts.demo_env import check_files

        check_files()
    with TemporaryDirectory(prefix="post-checker-uploads-") as uploads:
        instance = Stack(real, uploads)
        with httpx.Client(timeout=30, trust_env=False) as instance.http:
            try:
                instance.start()
                yield instance
            finally:
                instance.compose("down", "--timeout", "3")
