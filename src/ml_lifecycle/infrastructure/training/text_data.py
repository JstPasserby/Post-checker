"""Offline diagnostics and duplicate-grouped label-powerset stratification."""

import argparse
import hashlib
import random
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from ..inference.config import CATEGORIES, read_json
from .common import LABELS, SEED, split, write_json

PARTS = ("train", "validation", "test")
FRACTIONS = (0.8, 0.1, 0.1)


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def grouped_split(texts, labels, seed=SEED):
    """Keep normalized groups intact. Allocate rare label combinations first."""
    labels = np.asarray(labels)
    groups = defaultdict(list)
    for i, text in enumerate(texts):
        groups[normalize(text)].append(i)
    if len(groups) < 3:
        raise ValueError("Need at least three distinct comments")
    strata = defaultdict(list)
    for ids in groups.values():
        # A group with conflicting annotations is stratified by their union.
        pattern = tuple(np.max(labels[ids], axis=0))
        strata[pattern].append(ids)
    rng = random.Random(seed)
    reserved = max(1, round(len(texts) / 10))
    remaining = [len(texts) - 2 * reserved, reserved, reserved]
    parts = [[], [], []]
    groups_left = len(groups)
    for blocks in sorted(strata.values(), key=lambda x: sum(map(len, x))):
        rng.shuffle(blocks)
        count = sum(map(len, blocks))
        targets = [count * p for p in FRACTIONS]
        for block in sorted(blocks, key=len, reverse=True):
            fits = [k for k in range(3) if remaining[k] >= len(block)]
            empty = [k for k in range(3) if not parts[k]]
            if len(empty) == groups_left:
                fits = empty
            k = max(fits or range(3), key=lambda j: (targets[j], remaining[j]))
            parts[k].extend(block)
            remaining[k] -= len(block)
            targets[k] -= len(block)
            groups_left -= 1
    return dict(zip(PARTS, parts))


def distribution(labels):
    return {
        c: {
            "positive": int(y.sum()),
            "negative": int(len(y) - y.sum()),
            "prevalence": float(y.mean()),
        }
        for c, y in zip(CATEGORIES, labels.T)
    }


def load_data(dataset: Path):
    if dataset.suffix.lower() == ".parquet":
        frame = pd.read_parquet(dataset)
    elif dataset.suffix.lower() == ".csv":
        frame = pd.read_csv(dataset, keep_default_na=False)
    else:
        raise ValueError("Expected a CSV or Parquet file")
    columns = [LABELS[c] for c in CATEGORIES]
    values = frame[columns].to_numpy(dtype=float)
    if not ((values >= 0) & (values <= 1)).all():
        raise ValueError("Missing label or value outside [0, 1]")
    return (
        frame,
        frame.text.fillna("").astype(str).tolist(),
        (values >= 0.5).astype(int),
    )


def prepare(dataset: Path, out: Path, seed=SEED):
    _, texts, labels = load_data(dataset)
    ids = grouped_split(texts, labels, seed)
    fingerprint = hashlib.sha256(dataset.read_bytes()).hexdigest()
    manifest = {
        "sha256": fingerprint,
        "seed": seed,
        "categories": list(CATEGORIES),
        "mapping": LABELS,
        "cutoff": 0.5,
        "method": "nfkc-casefold-space-powerset-v1",
        "indices": ids,
    }
    path = out / "split.json"
    if path.exists() and read_json(path) != manifest:
        raise ValueError("Dataset or split changed. Use a new output directory.")
    if not path.exists():
        write_json(path, manifest)
    return texts, labels, ids


def diagnostics(dataset: Path, out: Path, seed=SEED):
    texts, labels, ids = prepare(dataset, out, seed)
    frame, _, _ = load_data(dataset)
    old_train, old_val = split(len(labels))
    keys = list(map(normalize, texts))
    counts = Counter(keys)
    annotations = defaultdict(set)
    for key, row in zip(keys, labels):
        annotations[key].add(tuple(row))
    old_keys = {keys[i] for i in old_train}
    old_overlap = [i for i in old_val if keys[i] in old_keys]
    new_sets = [{keys[i] for i in part} for part in ids.values()]
    report = {
        "rows": len(texts),
        "columns": list(frame.columns),
        "missing": frame.isna().sum().to_dict(),
        "empty": keys.count(""),
        "exact_duplicate_rows": len(texts) - len(set(texts)),
        "normalized_duplicate_rows": len(keys) - len(counts),
        "duplicate_groups": sum(n > 1 for n in counts.values()),
        "conflicting_groups": sum(len(values) > 1 for values in annotations.values()),
        "classes": distribution(labels),
        "cooccurrence": (labels.T @ labels).tolist(),
        "multiple_labels": int((labels.sum(axis=1) > 1).sum()),
        "old_validation_overlap_rows": len(old_overlap),
        "old_training_overlap_with_test": sum(keys[i] in old_keys for i in ids["test"]),
        "normalized_group_overlap": sum(map(len, new_sets)) - len(counts),
        "splits": {
            name: {"rows": len(part), "classes": distribution(labels[part])}
            for name, part in ids.items()
        },
    }
    write_json(out / "diagnostics.json", report)
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=SEED)
    diagnostics(**vars(parser.parse_args()))
