# ADR-0011: Authenticate moderation requests with environment-configured API keys

Status: Accepted
Date: 2026-12-17
Related: [ADR-0001](0001-adopt-ddd.md), [ADR-0014](0014-rfc7807-errors.md)

## Context

The [context map](../architecture.md) places Identity outside Content Moderation. The public API still needs to distinguish post submissions from moderator corrections.

## Options Considered

A full identity provider could manage users and token lifetimes. A small bearer-token dependency can enforce the user, moderator and service roles.

## Decision

Use a stub dependency that reads token and role pairs from `API_KEYS`. Require a bearer token for moderation routes except health and readiness. Users upload files and submit posts, moderators record feedback, and either role may read cases. A full identity provider is outside the current scope.

ML Lifecycle requires the `service` role on `POST /v1/ingest/feedback`. The publisher sends `SERVICE_API_KEY` as a bearer token, and the receiver checks its own `API_KEYS`. Missing or unknown keys return HTTP 401. Keys with the wrong role return HTTP 403.

## Consequences

Positive: Handlers can enforce role restrictions without accounts or an external service.
Negative: The stub identifies roles only and provides no ownership checks or automatic token expiry.
Mitigated by: Keep credentials in the environment, default to denying access and isolate token lookup in the API dependency.
