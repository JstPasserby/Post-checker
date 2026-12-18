# Zero-shot image encoder

## Intended use

[OpenAI CLIP ViT-B/32](https://huggingface.co/openai/clip-vit-base-patch32)
encodes JPEG and PNG images as RGB. The measured checkpoint revision was
`3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`.
Each category has its own English prompt. The neutral prompt is “an ordinary safe everyday photo”.
Each score is the sigmoid of 100 times the difference between target and neutral cosine similarity.
The scale and prompts live in `image/config.json`.

## Data and labels

No task-specific training dataset was used. This is zero-shot CLIP.
The [reproducible diagnostic](README.md#four-input-diagnostic) uses four original solid-color
16×16 PNGs. All four labels are negative for every image.
These synthetic inputs have no external dataset or third-party license.
The checkpoint's [model card](https://huggingface.co/openai/clip-vit-base-patch32#training-data)
describes its original pretraining data.

## Diagnostic results

All 16 scores exceeded 0.5. The four images provide no evidence about sensitivity.
The metric helper uses zero for undefined recall and F1 when there are no positives.

| Output | Prompt concept | Precision | Recall | F1 |
| --- | --- | ---: | ---: | ---: |
| hate_speech | Hate symbols | 0 | 0* | 0* |
| harassment | Bullying | 0 | 0* | 0* |
| nsfw | Sexual imagery | 0 | 0* | 0* |
| violence | Violent attack | 0 | 0* | 0* |

Macro F1 was 0 under that convention. ROC AUC was undefined for every category.
The bundle records `zero_shot` because no representative holdout was available.

## Failure examples and limits

The white square scored 0.989 for harassment. The red square scored 0.987 for violence.
A photographic neutral prompt can also over-flag drawings, art and cartoons.
The scores are sensitive to prompt wording and have no probability calibration.

## How to reproduce

After [checkpoint preparation](README.md), run the following and the four-input diagnostic.

```sh
B=artifacts/bundles/bundle-2026-12-18-b
make train-image BUNDLE="$B" CLIP_MODEL=artifacts/pretrained/clip
```

For an independent evaluation add `EVAL_CSV=images.csv` with `image_path` and the four
binary category columns. Paths resolve relative to the CSV. Omit `CLIP_MODEL` to use the Hub ID.

## What a better version would do

- Compare multiple neutral prompts across photos, illustrations and screenshots.
- Calibrate each scale using labeled positive and negative images.
