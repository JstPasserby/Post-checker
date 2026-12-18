# Text experiments and inference reliability

## Findings

Standard TF-IDF logistic regression with validation-selected cutoffs reached **0.1984 macro F1** on the grouped test split. Fresh two-layer BERT reached **0.1872**. Harassment was the only category with test F1 above 0.22 for either model. With 11–20 test positives in each rare category, this difference is insufficient evidence to choose a production classifier. Both original bundles remain unchanged.

## Data audit

The local [Civil Comments subset](text.md) contains 50,000 rows with SHA-256 `1d4cdc56661f0e32aee451277ee6d9e41149a357c747c5d246832a25a5ccd575`. Columns in file order are `text`, `toxicity`, `severe_toxicity`, `obscene`, `threat`, `insult`, `identity_attack`, `sexual_explicit`. Every column had zero missing values. No comments were empty after normalization. Only text goes into the models.

A label is positive at an annotation fraction **≥ 0.5**. This label cutoff is independent of any prediction threshold.

| Contract order | Source column | Positive | Negative | Prevalence | What the proxy misses |
| --- | --- | ---: | ---: | ---: | --- |
| hate_speech | identity_attack | 212 | 49,788 | 0.424% | Attacks on identity and policy definitions of hate speech can differ. |
| harassment | insult | 2,400 | 47,600 | 4.800% | A single insult cannot establish repeated targeting or intimidation. |
| nsfw | sexual_explicit | 115 | 49,885 | 0.230% | Sexual language omits other workplace-sensitive content and image context. |
| violence | threat | 142 | 49,858 | 0.284% | Descriptions of violence can lack a threat. Threats can be nonphysical. |

118 rows have multiple positive labels. Pairwise positive counts include rows with three or more labels.

| Co-occurrence | hate_speech | harassment | nsfw | violence |
| --- | ---: | ---: | ---: | ---: |
| hate_speech | 212 | 69 | 6 | 5 |
| harassment | 69 | 2,400 | 31 | 16 |
| nsfw | 6 | 31 | 115 | 3 |
| violence | 5 | 16 | 3 | 142 |

There were 795 extra exact duplicates and 834 extra normalized duplicates across 542 repeated groups. Fourteen groups had conflicting binary labels. Counts include each repeated row after the first. Repeated rows retain their original annotations in one split.

T8 shuffled row positions with Python seed 42 and used 45,000/5,000 rows. **149 validation rows** matched normalized training comments. The old training split also matched 4,483 rows in the new test split. The old checkpoint is evaluated exclusively on its original validation rows. Its result cannot serve as an independent comparison on the new test.

### Grouped split

Normalize with Unicode NFKC, case folding and whitespace collapse. Group by normalized text. Stratify groups by their union of positive labels, handling rare combinations first. Within each combination, seed 42 shuffles equal-sized groups. Allocate large groups first to the largest remaining combination deficit with split capacity. Group integrity takes priority over exact proportions. Train on original strings. No normalized text crossed split boundaries.

| Split | Rows | hate_speech | harassment | nsfw | violence |
| --- | ---: | ---: | ---: | ---: | ---: |
| Train | 40,000 | 171 (0.4275%) | 1,919 (4.7975%) | 93 (0.2325%) | 116 (0.2900%) |
| Validation | 5,000 | 21 (0.420%) | 241 (4.820%) | 11 (0.220%) | 13 (0.260%) |
| Test | 5,000 | 20 (0.400%) | 240 (4.800%) | 11 (0.220%) | 13 (0.260%) |

Author IDs, conversation IDs and dates are absent. Paraphrases, quoted passages, truncation and shared authors could still cause overlap. Repeated comments can carry extra statistical weight. The sampled subset's selection procedure is unknown.

## Why the original F1 scores were zero

The saved head maps indices 0–3 to the table order above, matching the explicit dataset mapping, inference and evaluation. Training supplies raw logits and float multi-hot labels to `BCEWithLogitsLoss`. Scoring applies one independent sigmoid per logit. There is no softmax or double sigmoid. Replaying the original split reproduced both reported aggregate metrics.

On that validation set the highest scores for three categories were below 0.5. There were **zero predicted positives** for all three, including every actual positive. This is the direct cause of zero F1. Their low average precision also indicates weak ranking. Adjusting cutoffs alone yielded many false positives. The original single epoch, short inputs, proxy labels and the positive-weight cap of 25 are plausible contributing factors. These experiments do not isolate their individual effects.

| T8 validation | Min | p05 | Median | p95 | Max | Predicted at 0.5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| hate_speech | 0.0546 | 0.0556 | 0.0585 | 0.2933 | 0.4801 | 0 |
| harassment | 0.1608 | 0.1731 | 0.2128 | 0.8254 | 0.8864 | 644 |
| nsfw | 0.0388 | 0.0404 | 0.0435 | 0.1793 | 0.3676 | 0 |
| violence | 0.0533 | 0.0579 | 0.0674 | 0.1903 | 0.3656 | 0 |

## Experimental protocol

- **TF-IDF** uses lowercase word unigrams and bigrams, sublinear term frequency, minimum document frequency 2 and up to 80,000 features. Only training text determines vocabulary and IDF. Four independent L2 logistic regressions use liblinear with C = 1. The standard and balanced variants share these features. Standard won by tuned validation macro F1, with standard preferred on ties. Only that variant was scored on test.
- **Fresh BERT** starts from the [original pretrained base](text.md), with a new head and no T8 classifier weights. CPU, one epoch, 64-token limit, batch 64, AdamW learning rate 0.0001 and seed 42. Positive weights are training negatives divided by positives in category order, 232.9181, 19.8442, 429.1075 and 343.8276. No cap was used. The trainer selects the lowest validation loss and supports patience 2. The one-epoch run had no early stopping. DistilBERT was configured but was not run.
- **Selection** uses validation only. Sweep distinct validation scores per category with score ≥ cutoff, maximizing binary F1 and choosing the largest threshold on ties. Single-class validation retains 0.5 with an explicit warning. Frozen cutoffs are carried to test without further tuning. T8 optimization is exploratory on its own validation data.
- **Reporting** uses unweighted category means and pooled counts for micro F1. AP is non-interpolated average precision. ROC AUC and AP are undefined for a single class. Precision is undefined without predicted positives and recall and F1 are undefined without positives. Undefined values appear as dashes or JSON null and are omitted from corresponding means. F1 is zero when positives exist but none are captured. The legacy registration summary retains its numeric zero convention.
- **Scope** is offline text classification. Thresholds do not affect continuous encoder scores, CLIP, fusion or moderation policy. Neither the text diagnostics nor model selection estimates end-to-end enforcement accuracy.

## Results

Each pair of F1 columns compares the same continuous scores at default and validation-selected cutoffs. Ranking metrics are unchanged by thresholding.

| Model | Split | Macro F1 0.5 | Macro F1 tuned | Micro F1 0.5 | Micro F1 tuned | Macro ROC AUC | Macro AP |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T8 B | Old validation | 0.0923 | 0.1713 | 0.3504 | 0.2704 | 0.7857 | 0.1367 |
| Standard LR | Validation | 0.0293 | 0.4351 | 0.0997 | 0.4801 | 0.9241 | 0.3367 |
| Balanced LR | Validation | 0.3447 | 0.4234 | 0.4692 | 0.4870 | 0.9308 | 0.3425 |
| Fresh BERT | Validation | 0.1032 | 0.3421 | 0.1247 | 0.3844 | 0.8907 | 0.2385 |
| Standard LR | Test | 0.0385 | 0.1984 | 0.1316 | 0.4525 | 0.9044 | 0.2194 |
| Fresh BERT | Test | 0.1072 | 0.1872 | 0.1299 | 0.4052 | 0.8478 | 0.1463 |

### Classification cutoffs

Use full precision from each local thresholds.json. The rounded values below describe the experiment.

| Model | hate_speech | harassment | nsfw | violence |
| --- | --- | --- | --- | --- |
| Default | 0.5000 | 0.5000 | 0.5000 | 0.5000 |
| T8 B | 0.308807 | 0.837332 | 0.300402 | 0.248254 |
| Standard LR | 0.017091 | 0.089001 | 0.005653 | 0.011725 |
| Balanced LR | 0.564733 | 0.545126 | 0.372204 | 0.863183 |
| Fresh BERT | 0.830521 | 0.767874 | 0.740887 | 0.792137 |

### Per-category metrics

N+ counts positive labels and Pred+ counts predictions. Each category has a fixed row (0.5) and a validation-tuned row.

#### T8 B · Old validation

| Category | Cutoff | N+ | Pred+ | P | R | F1 | ROC AUC | AP | TP | FP | TN | FN |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| hate_speech | 0.500000 | 25 | 0 | — | 0.0000 | 0.0000 | 0.8334 | 0.0448 | 0 | 0 | 4975 | 25 |
| hate_speech | 0.308807 | 25 | 223 | 0.0628 | 0.5600 | 0.1129 | 0.8334 | 0.0448 | 14 | 209 | 4766 | 11 |
| harassment | 0.500000 | 228 | 644 | 0.2500 | 0.7061 | 0.3693 | 0.8810 | 0.4770 | 161 | 483 | 4289 | 67 |
| harassment | 0.837332 | 228 | 225 | 0.4889 | 0.4825 | 0.4857 | 0.8810 | 0.4770 | 110 | 115 | 4657 | 118 |
| nsfw | 0.500000 | 11 | 0 | — | 0.0000 | 0.0000 | 0.7616 | 0.0165 | 0 | 0 | 4989 | 11 |
| nsfw | 0.300402 | 11 | 65 | 0.0308 | 0.1818 | 0.0526 | 0.7616 | 0.0165 | 2 | 63 | 4926 | 9 |
| violence | 0.500000 | 11 | 0 | — | 0.0000 | 0.0000 | 0.6667 | 0.0083 | 0 | 0 | 4989 | 11 |
| violence | 0.248254 | 11 | 166 | 0.0181 | 0.2727 | 0.0339 | 0.6667 | 0.0083 | 3 | 163 | 4826 | 8 |

#### Standard LR · Validation

| Category | Cutoff | N+ | Pred+ | P | R | F1 | ROC AUC | AP | TP | FP | TN | FN |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| hate_speech | 0.500000 | 21 | 0 | — | 0.0000 | 0.0000 | 0.9284 | 0.2305 | 0 | 0 | 4979 | 21 |
| hate_speech | 0.017091 | 21 | 18 | 0.3889 | 0.3333 | 0.3590 | 0.9284 | 0.2305 | 7 | 11 | 4968 | 14 |
| harassment | 0.500000 | 241 | 15 | 1.0000 | 0.0622 | 0.1172 | 0.8832 | 0.5020 | 15 | 0 | 4759 | 226 |
| harassment | 0.089001 | 241 | 306 | 0.4379 | 0.5560 | 0.4899 | 0.8832 | 0.5020 | 134 | 172 | 4587 | 107 |
| nsfw | 0.500000 | 11 | 0 | — | 0.0000 | 0.0000 | 0.9044 | 0.1673 | 0 | 0 | 4989 | 11 |
| nsfw | 0.005653 | 11 | 6 | 0.5000 | 0.2727 | 0.3529 | 0.9044 | 0.1673 | 3 | 3 | 4986 | 8 |
| violence | 0.500000 | 13 | 0 | — | 0.0000 | 0.0000 | 0.9804 | 0.4471 | 0 | 0 | 4987 | 13 |
| violence | 0.011725 | 13 | 13 | 0.5385 | 0.5385 | 0.5385 | 0.9804 | 0.4471 | 7 | 6 | 4981 | 6 |

#### Balanced LR · Validation

| Category | Cutoff | N+ | Pred+ | P | R | F1 | ROC AUC | AP | TP | FP | TN | FN |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| hate_speech | 0.500000 | 21 | 26 | 0.2692 | 0.3333 | 0.2979 | 0.9389 | 0.2319 | 7 | 19 | 4960 | 14 |
| hate_speech | 0.564733 | 21 | 22 | 0.3182 | 0.3333 | 0.3256 | 0.9389 | 0.2319 | 7 | 15 | 4964 | 14 |
| harassment | 0.500000 | 241 | 267 | 0.4719 | 0.5228 | 0.4961 | 0.8863 | 0.5205 | 126 | 141 | 4618 | 115 |
| harassment | 0.545126 | 241 | 213 | 0.5399 | 0.4772 | 0.5066 | 0.8863 | 0.5205 | 115 | 98 | 4661 | 126 |
| nsfw | 0.500000 | 11 | 4 | 0.2500 | 0.0909 | 0.1333 | 0.9147 | 0.1553 | 1 | 3 | 4986 | 10 |
| nsfw | 0.372204 | 11 | 8 | 0.3750 | 0.2727 | 0.3158 | 0.9147 | 0.1553 | 3 | 5 | 4984 | 8 |
| violence | 0.500000 | 13 | 18 | 0.3889 | 0.5385 | 0.4516 | 0.9832 | 0.4624 | 7 | 11 | 4976 | 6 |
| violence | 0.863183 | 13 | 9 | 0.6667 | 0.4615 | 0.5455 | 0.9832 | 0.4624 | 6 | 3 | 4984 | 7 |

#### Fresh BERT · Validation

| Category | Cutoff | N+ | Pred+ | P | R | F1 | ROC AUC | AP | TP | FP | TN | FN |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| hate_speech | 0.500000 | 21 | 726 | 0.0234 | 0.8095 | 0.0455 | 0.9116 | 0.0898 | 17 | 709 | 4270 | 4 |
| hate_speech | 0.830521 | 21 | 32 | 0.1875 | 0.2857 | 0.2264 | 0.9116 | 0.0898 | 6 | 26 | 4953 | 15 |
| harassment | 0.500000 | 241 | 715 | 0.2042 | 0.6058 | 0.3054 | 0.8402 | 0.3732 | 146 | 569 | 4190 | 95 |
| harassment | 0.767874 | 241 | 277 | 0.3755 | 0.4315 | 0.4015 | 0.8402 | 0.3732 | 104 | 173 | 4586 | 137 |
| nsfw | 0.500000 | 11 | 692 | 0.0130 | 0.8182 | 0.0256 | 0.9326 | 0.1807 | 9 | 683 | 4306 | 2 |
| nsfw | 0.740887 | 11 | 10 | 0.3000 | 0.2727 | 0.2857 | 0.9326 | 0.1807 | 3 | 7 | 4982 | 8 |
| violence | 0.500000 | 13 | 485 | 0.0186 | 0.6923 | 0.0361 | 0.8783 | 0.3102 | 9 | 476 | 4511 | 4 |
| violence | 0.792137 | 13 | 9 | 0.5556 | 0.3846 | 0.4545 | 0.8783 | 0.3102 | 5 | 4 | 4983 | 8 |

#### Standard LR · Test

| Category | Cutoff | N+ | Pred+ | P | R | F1 | ROC AUC | AP | TP | FP | TN | FN |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| hate_speech | 0.500000 | 20 | 0 | — | 0.0000 | 0.0000 | 0.9561 | 0.1378 | 0 | 0 | 4980 | 20 |
| hate_speech | 0.017091 | 20 | 20 | 0.2000 | 0.2000 | 0.2000 | 0.9561 | 0.1378 | 4 | 16 | 4964 | 16 |
| harassment | 0.500000 | 240 | 20 | 1.0000 | 0.0833 | 0.1538 | 0.9000 | 0.5622 | 20 | 0 | 4760 | 220 |
| harassment | 0.089001 | 240 | 319 | 0.4326 | 0.5750 | 0.4937 | 0.9000 | 0.5622 | 138 | 181 | 4579 | 102 |
| nsfw | 0.500000 | 11 | 0 | — | 0.0000 | 0.0000 | 0.8079 | 0.0636 | 0 | 0 | 4989 | 11 |
| nsfw | 0.005653 | 11 | 2 | 0.0000 | 0.0000 | 0.0000 | 0.8079 | 0.0636 | 0 | 2 | 4987 | 11 |
| violence | 0.500000 | 13 | 0 | — | 0.0000 | 0.0000 | 0.9537 | 0.1139 | 0 | 0 | 4987 | 13 |
| violence | 0.011725 | 13 | 7 | 0.1429 | 0.0769 | 0.1000 | 0.9537 | 0.1139 | 1 | 6 | 4981 | 12 |

#### Fresh BERT · Test

| Category | Cutoff | N+ | Pred+ | P | R | F1 | ROC AUC | AP | TP | FP | TN | FN |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| hate_speech | 0.500000 | 20 | 737 | 0.0204 | 0.7500 | 0.0396 | 0.8829 | 0.0868 | 15 | 722 | 4258 | 5 |
| hate_speech | 0.830521 | 20 | 36 | 0.1667 | 0.3000 | 0.2143 | 0.8829 | 0.0868 | 6 | 30 | 4950 | 14 |
| harassment | 0.500000 | 240 | 725 | 0.2234 | 0.6750 | 0.3358 | 0.8565 | 0.4133 | 162 | 563 | 4197 | 78 |
| harassment | 0.767874 | 240 | 275 | 0.4255 | 0.4875 | 0.4544 | 0.8565 | 0.4133 | 117 | 158 | 4602 | 123 |
| nsfw | 0.500000 | 11 | 710 | 0.0099 | 0.6364 | 0.0194 | 0.8071 | 0.0224 | 7 | 703 | 4286 | 4 |
| nsfw | 0.740887 | 11 | 14 | 0.0714 | 0.0909 | 0.0800 | 0.8071 | 0.0224 | 1 | 13 | 4976 | 10 |
| violence | 0.500000 | 13 | 516 | 0.0174 | 0.6923 | 0.0340 | 0.8445 | 0.0628 | 9 | 507 | 4480 | 4 |
| violence | 0.792137 | 13 | 3 | 0.0000 | 0.0000 | 0.0000 | 0.8445 | 0.0628 | 0 | 3 | 4984 | 13 |

## Interpretation and next steps

The standard baseline's tuned validation macro F1 of 0.4351 fell to 0.1984 on test. Harassment stayed close to 0.49, but NSFW dropped from three true positives to zero and violence dropped from seven to one. The transformer missed all 13 test threats. Neither test result establishes that one approach is consistently better. Each recovered threat changes test recall by about 7.7 percentage points.

Collect more labeled positives and audit the conflicting annotations. Compare grouped cross-validation on training data, reserve a separate threshold calibration fold and report uncertainty. Evaluate proxy-label errors against actual moderation labels and require a new untouched holdout for subsequent model choices.

## Startup reliability

The [benchmark](../../scripts/benchmark_inference.py) uses independent Python processes, a temporary SQLite database and a mocked registry lookup returning B's version. No model was promoted. The real bundle reads the same local weights and runs the unchanged image, text and fusion code on a white 16×16 PNG and “A sunny park”. Startup measures entry to the TestClient lifespan, excluding interpreter and application imports. Request times are wall-clock through in-process HTTP. Each run sends one initial request and five cached requests before checking readiness.

| Mode | Startup | First request | Median of next five |
| --- | ---: | ---: | ---: |
| Lazy, no prior readiness call | 75 ms | 19,522 ms | 262 ms |
| Startup warm-up | 30,367 ms | 232 ms | 199 ms |

T8 previously recorded 10.9 seconds for a cold request. Timing varies with CPU load and filesystem cache. Warm-up moved the expensive work into startup. This single comparison cannot establish tail latency or a service-level guarantee. Moderation retains its ten-second deadline. See [serving behavior](README.md#serving) for fallback, readiness and failure handling.

## Environment

Intel Core i5-1035G1, four cores and eight logical CPUs, about 3.7 GiB visible RAM, Linux x86-64 under WSL, Python 3.10.12 and PyTorch 2.8.0+cpu. CUDA was unavailable and PyTorch reported zero devices. The measured environment used Transformers 4.57.6, scikit-learn 1.7.2, NumPy 2.2.6 and pandas 2.3.3. Training and plotting libraries are confined to development requirements.

The pre-existing environment contains `httpx2==2.14.0`, which requires AnyIO ≥4.10 on Linux. FastAPI 0.104.1 requires AnyIO ≥3.7.1 and <4. Installed AnyIO 3.7.1 satisfies FastAPI. Installed package metadata showed no dependency requiring `httpx2`. The project uses `httpx`, with [a dev pin below 0.28](../adr/0016-dependency-pin-fastapi-httpx.md). The original source of the extra package is unknown. Nothing was uninstalled from the shared environment.

A fresh virtual environment passed `pip check` after installing runtime dependencies, then again after adding development requirements and the editable project. Runtime selected HTTPX 0.29.0 and development selected HTTPX 0.27.2. Neither resolved `httpx2`.

## Reproduction

Run from the repository root with the matching Parquet file. The two local BERT checkpoints serve different purposes. Training starts from the [downloaded Google base](README.md#checkpoint-preparation), and the historical replay and latency measurement need the unmodified T8 bundle B and local CLIP checkpoint. Only the latter two commands require the historical bundle. The offline artifacts live under `artifacts/t81/`. Use a fresh output directory for another run. The text trainer refuses to overwrite existing weights or a registered bundle.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -m pip install -r requirements-dev.txt -e .
.venv/bin/python -m pip check
# Prepare checkpoints before enabling offline mode.
export OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
export TOKENIZERS_PARALLELISM=false HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1
export EXPERIMENT=artifacts/t81-reproduction
make text-diagnostics
make text-baseline
make text-transformer DEVICE=cpu
make text-test
make text-legacy
make text-benchmark
```

The manifest contains file fingerprint, row positions, label order, threshold and seed. Set `SEED=42` and `DATASET=data/civil_comments_50k.parquet` to reproduce the defaults. Legacy replay always uses T8's original row split. To disable optimization set `OBJECTIVE=fixed` for a separate run. Model-specific `thresholds.json` files are frozen before test evaluation.

- `diagnostics.json` and `split.json` contain aggregate counts and split metadata. No comments are copied there.
- `legacy/validation/`, `tfidf/{standard,balanced}/validation/` and `bert/text/validation/` contain `metrics.json`, numeric `predictions.npz` and `curves.png` with precision-recall curves and histograms. Selected test output is in `tfidf/standard/test/` and `bert/test/`.
- `tfidf/selection.json` identifies the selected variant. Vocabulary, IDF, coefficients and intercepts are plain JSON or numeric NumPy files. `predict_saved` loads them with pickle disabled. The classical model stays offline.
- `bert/text/` contains safe model weights, tokenizer, configuration, training parameters, loss history, classification cutoffs and a registration-compatible metrics summary. No registry write occurs.
- `cold.json` and `warm.json` contain individual timings.

### Optional GPU run

DistilBERT was **not run**. On a CUDA workstation or Colab GPU runtime, start in the project checkout with the data available, install development requirements using a compatible CUDA PyTorch wheel and allow checkpoint access. In Colab use a shell cell and the active interpreter. Keep the split manifest alongside the classifier during transfer.

```sh
unset HF_HUB_OFFLINE
export PYTHONPATH=src
export RUN=artifacts/distilbert
python -m ml_lifecycle.infrastructure.training.train_text \
  --dataset data/civil_comments_50k.parquet --split-dir "$RUN" --out "$RUN/bert" \
  --base distilbert-base-uncased --device cuda --epochs 3 --learning-rate 2e-5 \
  --max-length 128 --batch-size 16 --seed 42 --class-weight balanced --patience 2 --plots
tar -czf distilbert-run.tar.gz -C "$RUN" split.json bert/text
```

Transfer the archive you created to the local checkout. Extract it into a new directory with `mkdir -p artifacts/imported && tar -xzf distilbert-run.tar.gz -C artifacts/imported`. Inspect validation metrics there. For a predeclared evaluation use `make text-test EXPERIMENT=artifacts/imported` with the same dataset and seed. Do not use test scores to adjust the run.
