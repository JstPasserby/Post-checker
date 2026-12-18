# Text classifier

## Current comparison

See [text experiments](text-experiments.md) for grouped splits, cutoff selection, per-class metrics, curves and reproducible commands. On the fresh grouped test the tuned two-layer BERT achieved macro F1 0.1872 and standard TF-IDF logistic regression achieved 0.1984. Neither experimental classifier is promoted. Classification cutoffs apply only to offline decisions. The inference path supplies continuous scores to fusion.

## Historical T8 candidate

This English caption classifier emits independent scores for all four moderation categories.
The CLI defaults to DistilBERT. The measured CPU run fine-tuned
[Google's two-layer uncased BERT](https://huggingface.co/google/bert_uncased_L-2_H-128_A-2)
at revision `30b0a37ccaaa32f332884b96992754e246e48c5f` with a new four-output head.

## Data and labels

The local `data/civil_comments_50k.parquet` has 50,000 rows from
[Civil Comments with Jigsaw labels](https://www.tensorflow.org/datasets/catalog/civil_comments)
(CC0). The original sampling procedure for this local subset is unknown.
Its SHA-256 is `1d4cdc56661f0e32aee451277ee6d9e41149a357c747c5d246832a25a5ccd575`.
An annotation fraction of at least 0.5 gives a positive label.
Seed 42 splits 45,000 training rows and 5,000 validation rows.
Training uses binary cross-entropy with positive weights capped at 25.

## Original T8 validation results

149 validation rows matched normalized training comments. This old split has no independent test set. Three categories had no prediction at or above 0.5. Replaying the original validation predictions with per-class cutoffs raised macro F1 to 0.1713 on those same rows.

The prediction threshold is 0.5. Undefined precision or recall counts as zero.

| Output | Source field | Positives in 50k | Precision | Recall | F1 |
| --- | --- | ---: | ---: | ---: | ---: |
| hate_speech | identity_attack | 212 | 0 | 0 | 0 |
| harassment | insult | 2,400 | 0.2500 | 0.7061 | 0.3693 |
| nsfw | sexual_explicit | 115 | 0 | 0 | 0 |
| violence | threat | 142 | 0 | 0 | 0 |
| Macro | | | 0.0625 | 0.1765 | 0.0923 |

Macro ROC AUC was 0.7857. Three categories had no true positives at this threshold.

## Failure examples and limits

“I will hurt you” received 0.087 for violence. “You are an idiot” received 0.503 for hate speech.
Threats cover only part of violence. Sarcasm and context-dependent abuse can go undetected.
The measured run truncates captions at 64 tokens. Do not use it for automatic enforcement.

## How to reproduce

With the original B checkpoint, matching Parquet file and [local environment](README.md), replay its validation data without writing to the bundle. For fresh training use the [experiment commands](text-experiments.md#reproduction).

```sh
make text-legacy
make evaluate-bundle BUNDLE=artifacts/bundles/bundle-2026-12-18-b DATASET=tests/ml_lifecycle/training/fixtures/comments.csv
```

The fixture command checks CLI behavior. Its 20 rows are separate from the validation table.
For new runs, train on the grouped 80% partition and select checkpoints and thresholds on the 10% validation partition. Reserve the remaining 10% for final testing.

## What a better version would do

- Collect more positive examples and validate per-category thresholds on a calibration split.
- Measure errors on quoted speech, sarcasm and benign references to identity.
