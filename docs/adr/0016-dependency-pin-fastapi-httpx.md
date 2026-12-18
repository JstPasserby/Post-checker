# ADR-0016: Keep HTTPX below 0.28 for the FastAPI test client

Status: Accepted
Date: 2026-12-18
Related: None

## Context

The test suite uses FastAPI 0.104.1 with Starlette 0.27.0. Starlette's `TestClient` passes the deprecated `app` argument to HTTPX. HTTPX 0.28 removed this argument.

## Options Considered

We can retain the compatible HTTPX version for development or upgrade FastAPI and Starlette together. The framework upgrade is outside the current scope and has not been attempted.

## Decision

While FastAPI is below 0.115, keep the `httpx<0.28` pin in `requirements-dev.txt`. The tested version is HTTPX 0.27.2. The runtime requirement remains `httpx`.

## Consequences

Positive: The API tests continue to run with the current Starlette test client.
Negative: Development environments remain on the older HTTPX line and emit a deprecation warning.
Mitigated by: Upgrade FastAPI to 0.115 or later first, then remove the pin, install the latest HTTPX and run the full suite.
