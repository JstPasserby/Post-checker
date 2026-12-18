"""Export just the aggregate T8.1 metrics needed by the offline dashboard."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "artifacts/t81"
STANDARD = "TF-IDF + Logistic Regression"
BALANCED = "Balanced Logistic Regression"
BERT = "Fresh two-layer BERT"
SPLITS = {
    "Validation": {
        STANDARD: "tfidf/standard/validation",
        BALANCED: "tfidf/balanced/validation",
        BERT: "bert/text/validation",
    },
    "Held-out test": {STANDARD: "tfidf/standard/test", BERT: "bert/test"},
    "Original T8": {"Original T8 BERT": "legacy/validation"},
}


def numbers(data, fields):
    result = {k: data[k] for k in fields.split()}
    if any(v is not None and not isinstance(v, (float, int)) for v in result.values()):
        raise ValueError("Only aggregate numbers may be exported")
    return result


def extract(path, categories):
    source = json.loads((SOURCE / path / "metrics.json").read_text())
    result = {}
    for key in ("default", "optimized"):
        data = source[key]
        result[key] = numbers(
            data, "f1_macro f1_micro roc_auc_macro average_precision_macro"
        )
        result[key]["per_category"] = {
            name: numbers(
                data["per_category"][name], "positive threshold precision recall f1"
            )
            for name in categories
        }
    return result


def main():
    categories = json.loads((ROOT / "contracts/categories.v1.json").read_text())[
        "categories"
    ]
    data = json.loads((SOURCE / "diagnostics.json").read_text())
    output = numbers(
        data,
        "rows exact_duplicate_rows normalized_duplicate_rows "
        "duplicate_groups conflicting_groups normalized_group_overlap "
        "old_validation_overlap_rows",
    )
    output["sizes"] = {
        k: numbers(data["splits"][k], "rows")["rows"]
        for k in ("train", "validation", "test")
    }
    output["classes"] = {
        k: numbers(data["classes"][k], "positive prevalence") for k in categories
    }
    output["results"] = {
        split: {model: extract(path, categories) for model, path in paths.items()}
        for split, paths in SPLITS.items()
    }
    (ROOT / "frontend/experiments.json").write_text(
        json.dumps(output, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
