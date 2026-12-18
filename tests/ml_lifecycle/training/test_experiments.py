from pathlib import Path

import numpy as np
import pytest

from ml_lifecycle.infrastructure.inference.config import CATEGORIES, read_json
from ml_lifecycle.infrastructure.training.evaluation import (
    evaluate,
    optimize_thresholds,
)
from ml_lifecycle.infrastructure.training.text_data import (
    grouped_split,
    load_data,
    normalize,
    prepare,
)
from ml_lifecycle.infrastructure.training.train_baseline import predict_saved, run

FIXTURE = Path(__file__).parent / "fixtures/comments.csv"


def test_multilabel_contract_order_and_cutoff():
    _, _, y = load_data(FIXTURE)
    assert CATEGORIES == ("hate_speech", "harassment", "nsfw", "violence")
    assert y[[4, 16, 3, 1]].tolist() == np.eye(4).tolist()


def test_duplicate_groups_cannot_leak():
    texts = [f"row {i}" for i in range(100)] + [" ＲOW   1 ", "row\t1", "ROW 5"]
    labels = np.eye(4, dtype=int)[np.arange(len(texts)) % 4]
    ids = grouped_split(texts, labels)
    assert ids == grouped_split(texts, labels)
    assert ids != grouped_split(texts, labels, 43)
    assert sorted(sum(ids.values(), [])) == list(range(len(texts)))
    sets = [{normalize(texts[i]) for i in rows} for rows in ids.values()]
    assert sum(map(len, sets)) == len(set.union(*sets)) == 100


def test_manifest_rejects_changed_seed_or_dataset(tmp_path):
    prepare(FIXTURE, tmp_path)
    with pytest.raises(ValueError, match="split changed"):
        prepare(FIXTURE, tmp_path, 7)
    changed = tmp_path / "different.csv"
    changed.write_text(FIXTURE.read_text().replace("sunny", "cloudy"))
    with pytest.raises(ValueError, match="split changed"):
        prepare(changed, tmp_path)


def test_threshold_ties_and_equal_scores():
    # Predicting the top one or all four yields F1 of 2/3.
    y = np.array([[1, 0, 0, 1], [0, 1, 0, 1], [0, 0, 0, 1], [1, 0, 0, 1]])
    p = np.array(
        [
            [0.9, 0.8, 0.3, 0.2],
            [0.8, 0.8, 0.2, 0.1],
            [0.7, 0.6, 0.1, 0.9],
            [0.6, 0.1, 0.4, 0.8],
        ]
    )
    assert list(optimize_thresholds(y, p).values()) == [0.9, 0.8, 0.5, 0.5]
    assert list(optimize_thresholds(y, p, "fixed").values()) == [0.5] * 4
    result = evaluate(y, p)["per_category"]
    assert result["nsfw"]["warning"] == "no positives"
    assert result["violence"]["warning"] == "no negatives"
    assert result["nsfw"]["f1"] is None
    assert result["violence"]["average_precision"] is None
    assert result["nsfw"]["roc_auc"] is None


def test_confusion_and_ranking_metrics():
    y = np.repeat([[1], [0], [1], [0]], 4, axis=1)
    p = np.repeat([[0.9], [0.6], [0.3], [0.1]], 4, axis=1)
    result = evaluate(y, p)
    row = result["per_category"]["hate_speech"]
    assert [row[k] for k in ("tp", "fp", "tn", "fn")] == [1] * 4
    assert row["precision"] == row["recall"] == 0.5
    assert result["f1_micro"] == result["f1_macro"] == 0.5
    assert result["roc_auc_macro"] == 0.75
    assert result["average_precision_macro"] == pytest.approx((1 + 2 / 3) / 2)
    assert evaluate(y, p * 0)["per_category"]["violence"]["precision"] is None


def test_fit_select_and_freeze_baseline(tmp_path):
    data = tmp_path / "comments.csv"
    data.write_text(
        "text,identity_attack,insult,sexual_explicit,threat\n"
        + "".join(
            f"topic{i % 4} word{i},"
            + ",".join(str(int(i % 4 == j)) for j in range(4))
            + "\n"
            for i in range(100)
        )
    )
    result = run(data, tmp_path)
    folder = tmp_path / "tfidf"
    chosen = read_json(folder / "selection.json")["selected"]
    assert result["optimized"]["f1_macro"] == 1
    scores = predict_saved(folder / chosen, ["topic2 unseen"])
    assert scores.shape == (1, 4)
    assert scores.argmax() == 2
    assert len(list(folder.glob("*/test/metrics.json"))) == 1
    cutoffs = read_json(folder / chosen / "thresholds.json")
    for name, row in result["optimized"]["per_category"].items():
        assert row["threshold"] == cutoffs[name]
    with np.load(folder / chosen / "model.npz", allow_pickle=False) as model:
        assert tuple(model["categories"]) == CATEGORIES
        assert model["weights"].shape[0] == 4


def test_training_only_weight_options():
    import torch

    from ml_lifecycle.infrastructure.training.train_text import positive_weights

    labels = torch.tensor([[1.0, 0.0], [0.0, 0.0], [0.0, 0.0], [0.0, 0.0]])
    assert positive_weights(labels, "none") is None
    assert positive_weights(labels, "balanced").tolist() == [3.0, 1.0]
    assert positive_weights(labels, "balanced", 2).tolist() == [2.0, 1.0]
