# ADR-0009: Fine-tune pretrained text models and use zero-shot CLIP

Status: Accepted
Date: 2026-12-18
Related: [ADR-0006](0006-model-bundle-version-tagging.md), [ADR-0008](0008-late-fusion-for-mvp.md)

## Context

The local [Civil Comments](https://www.tensorflow.org/datasets/catalog/civil_comments) subset has 50,000 English comments with annotation fractions. No labeled image training set accompanied it.

## Options Considered

Training encoders from scratch needs more data. Fine-tuning a pretrained text classifier and comparing CLIP prompts against a neutral prompt allow independent preparation.

## Decision

Use multi-label classification with a 0.5 label cutoff. Map `identity_attack` to `hate_speech`, `insult` to `harassment`, `sexual_explicit` to `nsfw` and `threat` to `violence`. The CLI defaults to DistilBERT. The measured CPU candidate used Google's two-layer uncased BERT for one epoch on 45,000 rows.

Use OpenAI CLIP ViT-B/32 zero-shot without task-specific image training. Ship weighted-average fusion behind `POST /v1/assess`. A separate local registration step creates a candidate for the existing promotion flow.

## Consequences

Positive: A local bundle can score actual captions and images without changing moderation.
Negative: Threats only approximate violence. Three rare categories had zero validation F1, and CLIP over-scored plain color patches.
Mitigated by: Keep candidates under review and publish separate [model cards](../models/README.md) with observed failures and evaluation limits.
