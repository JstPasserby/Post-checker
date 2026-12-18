# Late fusion

## Intended use

The measured bundle combines the [text](text.md) and [image](image.md) encoders.
Its base rule averages the two scores for each category with equal weights.
The [offline text experiment thresholds](text-experiments.md) never binarize these inputs.
It emits one bounded score per category tagged `fusion-<bundle_version>`.
An image-only demo bypasses averaging and reports `image-<bundle_version>`.

## Data and labels

No paired training dataset was supplied, so the registered bundle uses weighted averaging.
The optional two-layer MLP takes eight scores in contract order, text first, and uses
32 hidden units with ReLU and four logits trained with binary cross-entropy.
It needs a separate labeled CSV. For each category C, provide columns
`text_score_C`, `image_score_C` and `label_C`. Use out-of-sample encoder scores.

## Diagnostic results

The [four-input diagnostic](README.md#four-input-diagnostic) pairs original solid colors
with short captions from the repository fixture. It uses no external dataset or license.
Only the black pair carries a violence label and only the red pair carries harassment.
At 0.5 the following scores describe these four probes only.

| Output | Precision | Recall | F1 |
| --- | ---: | ---: | ---: |
| hate_speech | 0 | 0 | 0 |
| harassment | 0.2500 | 1.0000 | 0.4000 |
| nsfw | 0 | 0 | 0 |
| violence | 0.5000 | 1.0000 | 0.6667 |

Macro F1 was 0.2667 with undefined recall counted as zero.
Macro ROC AUC was 0.8333 over the two categories with both classes.
The registry uses text validation metrics as a baseline while paired validation is unavailable.

## Failure examples and limits

“A sunny park” on white scored 0.587 for harassment and 0.507 for NSFW.
“Meet at the library” on blue scored 0.551 for harassment.
Weighted averaging cannot learn cross-modal interaction or discount a misleading visual cue.

## How to reproduce

First follow both encoder cards. Then run the [diagnostic](README.md#four-input-diagnostic).

```sh
B=artifacts/bundles/bundle-2026-12-18-b
make train-fusion BUNDLE="$B"
DATABASE_URL=sqlite:///artifacts/registry.sqlite make register-bundle BUNDLE="$B"
```

To train the MLP instead, use a fresh bundle and pass `DATASET=paired.csv` to `make train-fusion`.
Registration requires text weights for the MLP. Its validation metrics take precedence.

## What a better version would do

- Compare learned fusion against each encoder on a representative paired test set.
- Evaluate disagreement between modalities and route uncertain cases to review.
