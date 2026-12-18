# ADR-0008: Keep late fusion behind the assessment contract

Status: Accepted
Date: 2026-12-18
Related: [ADR-0004](0004-acl-moderation-ml.md), [ADR-0006](0006-model-bundle-version-tagging.md), [ADR-0009](0009-finetune-pretrained-models.md)

## Context

Captions and images have different sources of error. The local Civil Comments subset supplies caption labels, and zero-shot CLIP supplies image scores. No paired moderation dataset was available for training fusion.

## Options Considered

A per-category weighted average can run with independently prepared encoders. An eight-input MLP can learn interactions from labeled pairs. A joint encoder would require a different training pipeline.

## Decision

Ship equal text and image weights per category. Both encoders follow the contract order of hate speech, harassment, NSFW and violence. [ADR-0009](0009-finetune-pretrained-models.md) maps the four text labels. Supplying a labeled score CSV enables an optional 8–32–4 MLP. The offline demo uses image scores alone because it has no text weights.

Keep fusion behind `POST /v1/assess` and tag fused signals with the bundle version. The published [assessment schema](../../contracts/assess.v1.schema.json) stays unchanged.

## Consequences

Positive: Independent encoders and fusion can change together through one promotion.
Negative: Averaging cannot learn cross-modal interactions. Overconfident CLIP scores caused false positives on blank images.
Mitigated by: Review the [fusion diagnostics](../models/fusion.md) and obtain paired validation data before relying on these scores for enforcement.
