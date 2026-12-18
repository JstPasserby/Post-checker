# ADR-0005: Use feedback_export.v1 as the published language for moderator feedback

Status: Accepted
Date: 2026-12-18
Related: [ADR-0002](0002-two-postgres-schemas.md), [ADR-0003](0003-inprocess-bus-and-outbox.md)

## Context

The [feedback sequence](../sequences.md) sends moderator corrections to ML Lifecycle for retraining. Each context owns its schema and must be able to change how it stores records independently.

## Options Considered

Reading the moderation tables directly would couple ingestion to their layout. Forwarding internal outbox events would expose the producer's event format. A versioned export gives both contexts a stable contract.

## Decision

Moderation publishes JSON batches from its outbox to ML Lifecycle through `POST /v1/ingest/feedback`. The [versioned schema](../../contracts/feedback_export.v1.schema.json) requires `schema_version` equal to `feedback_export.v1`, a UUID `batch_id`, a UTC `produced_at` and a nonempty `records` array. Neither context reads the other's tables.

Each record carries `feedback_id`, `case_id`, `image_ref` (`storage_key`, `sha256`), `caption`, `original` (`decision`, `primary_category`, `model_bundle_version`), `corrected` (`decision`, `category`), `is_correct` and UTC `created_at`. The original category and both correction values may be null. ML Lifecycle deduplicates by the stable `feedback_id` from `feedback.public_id`. A repeated ID preserves the first record and returns its zero-based input index with reason `duplicate`, even when the batch ID changes.

Incomplete outbox rows are skipped by the builder and remain pending; they must not block publication of complete records.

## Consequences

Positive: Both contexts can validate the same payload and evolve their storage independently.
Negative: Breaking changes require coordination between producer and consumer.
Mitigated by: Publish a new schema version for incompatible changes and keep the existing version available during the transition.
