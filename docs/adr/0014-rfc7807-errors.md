# ADR-0014: Return RFC 7807 Problem Details for moderation API errors

Status: Accepted
Date: 2026-12-17
Related: [ADR-0010](0010-sync-assessment-with-timeout.md), [ADR-0011](0011-api-keys-identity-out-of-scope.md)

## Context

Clients need to distinguish invalid requests, conflicting operations and upstream assessment failures. Framework validation errors and domain exceptions have different representations.

## Options Considered

Endpoint-specific payloads require clients to understand each handler. RFC 7807 supplies common fields for both machine-readable classification and human-readable details.

## Decision

Return `application/problem+json` with `type`, `title`, `status`, `detail` and `instance` for every moderation API error. The [API conventions](../api-conventions.md) define the mappings, including HTTP 409 for invalid case transitions and HTTP 400 for invalid domain input.

## Consequences

Positive: Clients can branch on a stable problem type across endpoints.
Negative: Every new failure category needs a consistent public representation.
Mitigated by: Centralize translation in the API and reuse the same representation for replayed failures. Keep internal exceptions out of client responses.
