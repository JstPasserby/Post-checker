# ADR-0003: Use an in-process event bus with a transactional outbox for feedback

Status: Accepted
Date: 2026-12-17
Related: [ADR-0001](0001-adopt-ddd.md), [ADR-0002](0002-two-postgres-schemas.md)

## Context

The [interaction sequences](../sequences.md) show two delivery needs. Saving a case triggers `ModerationDecided` for local handlers. Feedback accepted through `POST /feedback` must remain available to a scheduled export job even if the service restarts.

## Options Considered

An in-memory bus alone can lose pending exports on restart. Sending feedback directly to the worker introduces a failure window between saving the correction and delivering it. A transactional outbox lets the database commit the correction and the pending event together.

## Decision

Use an in-process bus for local events such as `ModerationDecided`. For feedback export, insert `FeedbackRecorded` into the [moderation outbox](../db.md) in the same transaction as the feedback record. The export job polls unpublished entries, publishes `feedback_export.v1` and then sets `published_at`.

## Consequences

Positive: Local handlers can react immediately, and committed feedback survives an interruption before export.
Negative: Polling delays delivery. A crash after publication but before the database update can cause a repeat export.
Mitigated by: The job can resume from entries with no `published_at` timestamp. Each entry has a stable ID that can help identify repeated work on retry.
