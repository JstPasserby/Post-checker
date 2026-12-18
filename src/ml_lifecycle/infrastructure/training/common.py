import json
from itertools import groupby
from pathlib import Path
from statistics import mean

from ..inference.config import CATEGORIES

SEED = 42
LABELS = {
    "hate_speech": "identity_attack",
    "harassment": "insult",
    "nsfw": "sexual_explicit",
    "violence": "threat",
}


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def probability(value: str | float) -> float:
    score = float(value)
    if not 0 <= score <= 1:
        raise ValueError("Expected a value in [0, 1]")
    return score


def text_data(path: Path):
    from datasets import load_dataset

    kind = path.suffix.lower().lstrip(".")
    if kind not in {"csv", "parquet"}:
        raise ValueError("Expected a CSV or Parquet file")
    rows = load_dataset(kind, data_files=str(path), split="train")
    captions = rows["text"]
    labels = [
        [int(probability(value) >= 0.5) for value in row]
        for row in zip(*(rows[LABELS[c]] for c in CATEGORIES))
    ]
    return captions, labels


def split(size: int) -> tuple[list[int], list[int]]:
    import random

    if size < 2:
        raise ValueError("Training requires at least two rows")
    indices = list(range(size))
    random.Random(SEED).shuffle(indices)
    cutoff = int(size * 0.9)
    return indices[:cutoff], indices[cutoff:]


def _auc(pairs: list[tuple[float, int]]) -> float | None:
    """Fraction of positive-negative pairs in score order, with ties worth half."""
    wins = negatives = positives = 0
    for _, group in groupby(sorted(pairs), key=lambda pair: pair[0]):
        labels = [label for _, label in group]
        pos = sum(labels)
        neg = len(labels) - pos
        wins += pos * (negatives + neg / 2)
        negatives += neg
        positives += pos
    return wins / (positives * negatives) if positives and negatives else None


def metrics(labels, scores) -> dict:
    if not labels or len(labels) != len(scores):
        raise ValueError("Expected one prediction per labeled example")
    per_category = {}
    aucs = []
    for i, category in enumerate(CATEGORIES):
        pairs = [(s[i], y[i]) for s, y in zip(scores, labels)]
        tp = sum(y for s, y in pairs if s >= 0.5)
        p = tp / max(1, sum(s >= 0.5 for s, _ in pairs))
        r = tp / max(1, sum(y for _, y in pairs))
        per_category[category] = {
            "p": p,
            "r": r,
            "f1": 2 * p * r / (p + r) if p + r else 0.0,
        }
        auc = _auc(pairs)
        if auc is not None:
            aucs.append(auc)
    return {
        "f1_macro": mean(row["f1"] for row in per_category.values()),
        "precision": mean(row["p"] for row in per_category.values()),
        "recall": mean(row["r"] for row in per_category.values()),
        "auc": mean(aucs) if aucs else None,
        "per_category": per_category,
    }
