"""Offline TF-IDF baseline. The two contenders share a train-only vocabulary."""

import argparse
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from ..inference.config import CATEGORIES, read_json
from .common import SEED, write_json
from .evaluation import report, validation_report
from .text_data import prepare


def fit_classifiers(x, y, balanced, seed=SEED):
    weights = []
    intercept = []
    for name, column in zip(CATEGORIES, y.T):
        if np.unique(column).size < 2:
            raise ValueError(f"Training requires both classes for {name}")
        model = LogisticRegression(
            class_weight="balanced" if balanced else None,
            solver="liblinear",
            max_iter=400,
            random_state=seed,
        )
        model.fit(x, column)
        weights.append(model.coef_[0])
        intercept.append(model.intercept_[0])
    return np.array(weights), np.array(intercept)


def predict(x, weights, intercept):
    logits = x @ weights.T + intercept
    return np.exp(-np.logaddexp(0, -logits))


def make_vectorizer(vocabulary=None):
    return TfidfVectorizer(
        vocabulary=vocabulary,
        ngram_range=(1, 2),
        min_df=2,
        max_features=80000,
        sublinear_tf=True,
        dtype=np.float32,
    )


def predict_saved(path: Path, texts):
    """Reconstruct the fixed training vocabulary from data-only artifacts."""
    vectorizer = make_vectorizer(read_json(path.parent / "vocabulary.json"))
    vectorizer.idf_ = np.load(path.parent / "idf.npy", allow_pickle=False)
    with np.load(path / "model.npz", allow_pickle=False) as model:
        if tuple(model["categories"]) != CATEGORIES:
            raise ValueError("Unexpected label order")
        return predict(
            vectorizer.transform(texts), model["weights"], model["intercept"]
        )


def run(dataset: Path, out: Path, seed=SEED, plots=False, objective="f1"):
    texts, y, parts = prepare(dataset, out, seed)
    train, val = parts["train"], parts["validation"]
    folder = out / "tfidf"
    vectorizer = make_vectorizer()
    x = vectorizer.fit_transform(texts[i] for i in train)
    validation = vectorizer.transform(texts[i] for i in val)
    write_json(
        folder / "vocabulary.json",
        {k: int(v) for k, v in vectorizer.vocabulary_.items()},
    )
    np.save(folder / "idf.npy", vectorizer.idf_, allow_pickle=False)
    performance = {}
    for name in ("standard", "balanced"):
        path = folder / name
        w, b = fit_classifiers(x, y[train], name == "balanced", seed)
        result = validation_report(
            path, y[val], predict(validation, w, b), plots=plots, objective=objective
        )
        np.savez(path / "model.npz", weights=w, intercept=b, categories=CATEGORIES)
        performance[name] = result["optimized"]["f1_macro"]
        print(name, performance[name], flush=True)
    if any(value is None for value in performance.values()):
        raise ValueError("Validation needs positive examples for selection")
    selected = max(performance, key=performance.get)
    write_json(
        folder / "selection.json",
        {
            "selected": selected,
            "validation_macro_f1": performance,
            "objective": objective,
            "seed": seed,
            "features": x.shape[1],
        },
    )
    # Freeze both model and cutoffs before transforming any test comments.
    path = folder / selected
    thresholds = read_json(path / "thresholds.json")
    test = parts["test"]
    with np.load(path / "model.npz", allow_pickle=False) as model:
        scores = predict(
            vectorizer.transform(texts[i] for i in test),
            model["weights"],
            model["intercept"],
        )
    return report(path / "test", y[test], scores, thresholds, plots=plots)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--objective", choices=["fixed", "f1"], default="f1")
    parser.add_argument("--plots", action="store_true")
    run(**vars(parser.parse_args()))
