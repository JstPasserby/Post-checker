# ADR-0010: Assess posts synchronously with a ten-second deadline

Status: Accepted
Date: 2026-12-17
Related: [ADR-0004](0004-acl-moderation-ml.md), [ADR-0007](0007-policy-as-value-object.md), [ADR-0014](0014-rfc7807-errors.md)

## Context

The [submission sequence](../sequences.md) needs an assessment before policy can produce a decision. An unresponsive ML service could leave the original HTTP request waiting indefinitely.

## Options Considered

Synchronous assessment returns a decision in the submission response. Returning HTTP 202 and polling for completion would require a separate execution and recovery mechanism.

## Decision

Give the synchronous call to `POST /v1/assess` a ten-second budget. On success, evaluate policy and return HTTP 201. On a contract violation, service failure or timeout, persist the case as `FAILED_ASSESSMENT`, skip policy evaluation and return HTTP 502, 503 or 504 respectively.

Use one row per route and key in [`moderation.idempotency_keys`](../db.md). A fresh request reserves the key and stores the request hash and case ID. After an assessment failure, commit the failed case with both response fields `NULL`. Never cache a 5xx response. An identical retry locks the row and reassesses the same case. A changed body or a closed case returns HTTP 409. On success, store the HTTP 201 status and body in that row for subsequent replays.

## Consequences

Positive: A successful submission includes the decision in one round trip.
Negative: A slow assessment holds a request and its database transaction open.
Mitigated by: Bound the wait and ignore late results. HTTP 202 with polling remains a future option.
