"""Offline multi-label scoring. Thresholds never change the continuous API signals."""

from pathlib import Path
from statistics import mean

import numpy as np
from sklearn.metrics import (
    average_precision_score,
    precision_recall_curve,
    roc_auc_score,
)

from ..inference.config import CATEGORIES
from .common import write_json

DEFAULT = dict.fromkeys(CATEGORIES, 0.5)


def _arrays(labels, scores):
    y = np.asarray(labels)
    p = np.asarray(scores, dtype=float)
    if (
        y.shape != p.shape
        or y.ndim != 2
        or y.shape[1] != len(CATEGORIES)
        or not len(y)
        or not np.isin(y, [0, 1]).all()
        or not ((0 <= p) & (p <= 1)).all()
    ):
        raise ValueError(
            "Expected nonempty binary labels and probabilities in contract order"
        )
    return y.astype(bool), p


def optimize_thresholds(validation_labels, validation_scores, objective="f1"):
    """Sweep unique observed scores, preferring the largest cutoff on exact F1 ties."""
    y, p = _arrays(validation_labels, validation_scores)
    if objective not in ("fixed", "f1"):
        raise ValueError("Expected f1 or fixed")
    thresholds = DEFAULT.copy()
    for name, truth, score in zip(CATEGORIES, y.T, p.T):
        positives = int(truth.sum())
        if objective == "fixed" or positives in (0, len(truth)):
            continue
        order = np.argsort(-score)
        ordered = score[order]
        ends = np.flatnonzero(np.r_[ordered[1:] != ordered[:-1], True])
        tp = truth[order].cumsum()[ends]
        f1 = 2 * tp / (positives + ends + 1)
        thresholds[name] = float(ordered[ends[f1.argmax()]])
    return thresholds


def _ratio(n, d):
    return n / d if d else None


def evaluate(labels, scores, thresholds=None):
    y, p = _arrays(labels, scores)
    thresholds = DEFAULT if thresholds is None else thresholds
    per = {}
    total_tp = total_fp = total_fn = 0
    for name, truth, score in zip(CATEGORIES, y.T, p.T):
        cutoff = thresholds[name]
        if not 0 <= cutoff <= 1:
            raise ValueError("Invalid threshold")
        predicted = score >= cutoff
        tp = int((truth & predicted).sum())
        fp = int((~truth & predicted).sum())
        fn = int((truth & ~predicted).sum())
        tn = len(y) - tp - fp - fn
        total_tp += tp
        total_fp += fp
        total_fn += fn
        both = 0 < tp + fn < len(y)
        per[name] = dict(
            positive=tp + fn,
            negative=fp + tn,
            predicted_positive=tp + fp,
            tp=tp,
            fp=fp,
            tn=tn,
            fn=fn,
            threshold=cutoff,
            precision=_ratio(tp, tp + fp),
            recall=_ratio(tp, tp + fn),
            f1=_ratio(2 * tp, 2 * tp + fp + fn) if tp + fn else None,
            roc_auc=float(roc_auc_score(truth, score)) if both else None,
            average_precision=float(average_precision_score(truth, score))
            if both
            else None,
            warning=None if both else ("no negatives" if tp + fn else "no positives"),
        )

    def macro(key):
        values = [row[key] for row in per.values() if row[key] is not None]
        return mean(values) if values else None

    return dict(
        per_category=per,
        f1_macro=macro("f1"),
        f1_micro=_ratio(2 * total_tp, 2 * total_tp + total_fp + total_fn),
        roc_auc_macro=macro("roc_auc"),
        average_precision_macro=macro("average_precision"),
    )


def _plots(path, y, p, thresholds):
    from matplotlib.figure import Figure

    fig = Figure(figsize=(11, 12), layout="constrained")
    for name, truth, score, (pr, hist) in zip(CATEGORIES, y.T, p.T, fig.subplots(4, 2)):
        if truth.any() and not truth.all():
            precision, recall, _ = precision_recall_curve(truth, score)
            pr.step(recall, precision, where="post", color="#116466")
            pr.axhline(truth.mean(), linestyle=":", color="gray")
        else:
            pr.text(0.3, 0.5, "Single class")
        pr.set(
            title=name, xlabel="Recall", ylabel="Precision", xlim=(0, 1), ylim=(0, 1.03)
        )
        hist.hist(
            [score[~truth], score[truth]],
            bins=np.linspace(0, 1, 51),
            label=["Negative", "Positive"],
            color=["#255784", "#dc6726"],
            log=True,
        )
        hist.axvline(0.5, ls=":", color="black", label="Default")
        hist.axvline(thresholds[name], ls="--", color="#116466", label="Validation")
        hist.set(xlabel="Continuous score", ylabel="Count (log)", xlim=(0, 1))
        hist.legend(fontsize=8)
    fig.savefig(path, dpi=130)


def report(folder: Path, labels, scores, thresholds, *, plots=False):
    y, p = _arrays(labels, scores)
    result = {"default": evaluate(y, p), "optimized": evaluate(y, p, thresholds)}
    result["distribution"] = {}
    for name, truth, score in zip(CATEGORIES, y.T, p.T):
        result["distribution"][name] = {}
        for key, values in (
            ("all", score),
            ("positive", score[truth]),
            ("negative", score[~truth]),
        ):
            result["distribution"][name][key] = (
                dict(
                    zip(
                        ("min", "p05", "median", "p95", "max"),
                        np.quantile(values, [0, 0.05, 0.5, 0.95, 1]).tolist(),
                    )
                )
                if len(values)
                else None
            )
    write_json(folder / "metrics.json", result)
    np.savez_compressed(
        folder / "predictions.npz", labels=y, scores=p, categories=CATEGORIES
    )
    if plots:
        _plots(folder / "curves.png", y, p, thresholds)
    return result


def validation_report(folder, labels, scores, *, plots=False, objective="f1"):
    thresholds = optimize_thresholds(labels, scores, objective)
    write_json(folder / "thresholds.json", thresholds)
    result = report(folder / "validation", labels, scores, thresholds, plots=plots)
    # Retain the registration interface for text bundles (default cutoffs).
    per = result["default"]["per_category"]
    if all(row["warning"] is None for row in per.values()):
        write_json(
            folder / "metrics.json",
            {
                "f1_macro": result["default"]["f1_macro"],
                "auc": result["default"]["roc_auc_macro"],
                "precision": mean(row["precision"] or 0.0 for row in per.values()),
                "recall": mean(row["recall"] for row in per.values()),
                "per_category": {
                    name: dict(p=row["precision"] or 0.0, r=row["recall"], f1=row["f1"])
                    for name, row in per.items()
                },
            },
        )
    return result
