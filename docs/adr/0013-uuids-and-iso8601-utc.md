# ADR-0013: Use UUIDv4 for case IDs and ISO 8601 UTC for API timestamps

Status: Accepted
Date: 2026-12-17
Related: [ADR-0004](0004-acl-moderation-ml.md), [ADR-0006](0006-model-bundle-version-tagging.md)

## Context

The [submission sequence](../sequences.md) creates a moderation case before its first database write. The case ID connects the post to its assessment and decision. Reviewers also need to compare the time the assessment was produced with the times the case was created and decided.

## Options Considered

Sequential database IDs are easy to enumerate and require a database allocation. Random UUIDs let the domain assign an opaque ID at submission. Local timestamps without an offset can be ambiguous when the ML service and moderation service run in different time zones.

## Decision

When the caller supplies no case ID, `ModerationCase.submit()` generates a UUIDv4 in the domain using Python's `uuid4()`. The repository preserves that ID. Random IDs make it difficult to guess other case IDs by counting up from a known one.

The feedback repository generates a separate UUIDv4 in Python for each new row and stores it in the unique, non-null `feedback.public_id` column. API responses and outbox events expose this stored value as `feedback_id`. The integer `feedback.id` remains the internal primary key for database references.

Store timestamps in UTC. The [persistence mapping](../../src/moderation/infrastructure/persistence/models.py) uses `DateTime(timezone=True)`, rejects naive datetimes on write and converts aware values to UTC. Serialize timestamps in API payloads as ISO 8601 UTC with a trailing `Z`, for example `2026-12-17T14:30:00Z`.

## Consequences

Positive: The case ID is available before persistence, and timestamps from different services can be compared directly.
Negative: Sorting UUIDv4 values does not put cases in submission order.
Mitigated by: Use [`moderation_case.created_at`](../db.md) when comparing submission times.
