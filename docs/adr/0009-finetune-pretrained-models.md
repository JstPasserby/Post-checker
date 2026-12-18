# ADR-0009: Plan to fine-tune pretrained text and image models

Status: Accepted
Date: 2026-12-18
Related: [ADR-0006](0006-model-bundle-version-tagging.md), [ADR-0008](0008-late-fusion-for-mvp.md)

## Context

The MVP exercises the moderation workflow with a deterministic stub. It has no trained text or image models.

## Options Considered

Training from scratch requires a large labeled dataset. Fine-tuning starts with pretrained models and adapts them to the moderation categories.

## Decision

Use pretrained models as the starting point for future training. Replace the stub inside the ML service behind `POST /v1/assess` and keep the response fields and bundle version convention unchanged. Moderation continues to use the same client.

## Consequences

Positive: Model development can proceed independently of moderation.
Negative: Pretrained models may carry biases or perform poorly on local data.
Mitigated by: Measure per-category performance on held-out labeled posts before promotion.
