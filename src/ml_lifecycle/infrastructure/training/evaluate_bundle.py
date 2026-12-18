"""Score a text checkpoint without modifying the model or calibrating on test."""

import argparse
from pathlib import Path

import torch

from ..inference.config import CATEGORIES, read_json
from ..inference.text_encoder import TextEncoder
from .common import SEED, split
from .evaluation import evaluate as classify
from .evaluation import report, validation_report
from .text_data import load_data, prepare


@torch.no_grad()
def predict(bundle, texts, indices, batch_size=64):
    encoder = TextEncoder.load(bundle.name, bundle.parent)
    outputs = []
    for i in range(0, len(indices), batch_size):
        tokens = encoder.tokenizer(
            [texts[j] for j in indices[i : i + batch_size]],
            max_length=encoder.max_length,
            padding=True,
            truncation=True,
            return_tensors="pt",
        )
        raw = encoder.model(**tokens.to(encoder.model.device)).logits
        outputs.extend(raw.sigmoid().tolist())
    return outputs


def evaluate(bundle: Path, dataset: Path):
    """Existing CLI for a separate labeled file, using fixed cutoffs."""
    _, texts, labels = load_data(dataset)
    result = classify(labels, predict(bundle, texts, list(range(len(texts)))))
    print("category P R F1")
    rows = {}
    for name in CATEGORIES:
        values = result["per_category"][name]
        rows[name] = {
            "p": values["precision"],
            "r": values["recall"],
            "f1": values["f1"],
        }
        print(
            name, *(f"{v:.4f}" if v is not None else "N/A" for v in rows[name].values())
        )
    print(f"f1_macro={result['f1_macro']} auc={result['roc_auc_macro']}")
    return dict(result, per_category=rows)


def experiment(bundle, dataset, out, mode, seed=SEED, plots=False, objective="f1"):
    if out.resolve().is_relative_to(bundle.resolve()):
        raise ValueError("Write diagnostics outside the bundle")
    if mode == "legacy-validation":
        _, texts, y = load_data(dataset)
        _, ids = split(len(texts))
        return validation_report(
            out / "legacy",
            y[ids],
            predict(bundle, texts, ids),
            plots=plots,
            objective=objective,
        )
    training = read_json(bundle / "text/training.json")
    texts, y, parts = prepare(dataset, out, seed)
    manifest = read_json(out / "split.json")
    if training["seed"] != seed or training["split_sha256"] != manifest["sha256"]:
        raise ValueError("Test split must match the training manifest")
    thresholds = read_json(bundle / "text/thresholds.json")
    ids = parts["test"]
    return report(
        out / bundle.name / "test",
        y[ids],
        predict(bundle, texts, ids),
        thresholds,
        plots=plots,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("artifacts/t81"))
    parser.add_argument(
        "--mode", choices=["external", "legacy-validation", "test"], default="external"
    )
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--plots", action="store_true")
    parser.add_argument("--objective", choices=["fixed", "f1"], default="f1")
    args = parser.parse_args()
    if args.mode == "external":
        evaluate(args.bundle, args.dataset)
    else:
        experiment(**vars(args))
