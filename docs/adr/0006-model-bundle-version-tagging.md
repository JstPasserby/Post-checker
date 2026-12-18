# ADR-0006: Tag each assessment with the model bundle version

Status: Accepted
Date: 2026-12-17
Related: [ADR-0004](0004-acl-moderation-ml.md), [ADR-0007](0007-policy-as-value-object.md)

## Context

The [moderation process](../processes.md) combines text and image encoders with a fusion head. The [promotion sequence](../sequences.md) can change the active bundle between the original assessment and a later review. Looking up the current champion during review could attribute the assessment to the wrong bundle.

## Options Considered

Recording only `Signal.model_version` identifies individual model outputs but leaves the combination implicit. Recording a bundle version alongside the signal versions identifies both the combination and its individual contributors.

## Decision

Carry the `model_bundle_version` returned by `/assess` on [`Assessment`](../domain.md) and persist it in [`MODERATION_CASE.model_bundle_version`](../db.md). Retain `SIGNAL.model_version` for each signal. A promotion changes the active bundle for subsequent assessments and leaves earlier case tags intact.

## Consequences

Positive: Reviewers can trace a case to the bundle that produced its signals even after another model becomes champion.
Negative: During promotion, the active version may change while an assessment request is in flight.
Mitigated by: Take the version from the same response as the signals, avoiding a separate lookup of the active version when saving the case.


The ML service is the source of truth for the champion bundle. `POST /v1/assess` returns its version as `model_bundle_version` on subsequent requests. See [ADR-0017](0017-model-promotion-rules.md).
