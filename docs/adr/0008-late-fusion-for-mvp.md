# ADR-0008: Keep late fusion behind the assessment contract

Status: Accepted
Date: 2026-12-18
Related: [ADR-0004](0004-acl-moderation-ml.md), [ADR-0006](0006-model-bundle-version-tagging.md)

## Context

A post contains an image and a caption. The MVP needs repeatable category scores while the team evaluates how to combine these inputs.

## Options Considered

A joint encoder processes both inputs together. Late fusion scores the inputs separately and combines the results.

## Decision

The MVP uses deterministic hash scores. When trained models are available, combine their text and image scores inside the ML service behind `POST /v1/assess`. Keep the [assessment contract](../../contracts/assess.v1.schema.json) stable so moderation needs no changes.

## Consequences

Positive: The team can evaluate each input separately.
Negative: The stub provides no evidence of model accuracy or fusion quality.
Mitigated by: Evaluate combined scores against both individual models before replacing the stub.
