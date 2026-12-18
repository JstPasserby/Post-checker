"""Offline experiment viewer. No training dependencies or row-level data."""

import json
from html import escape
from pathlib import Path

import streamlit as st
from ui import CATEGORIES, heading, section, stats, table


def number(value):
    return "—" if value is None else f"{value:.4f}"


def comparison(results, ceiling):
    chart = [
        '<div class="legend"><span>Default (0.50)</span><span>Optimized</span></div>'
    ]
    for model, scores in results.items():
        chart.append(f'<div class="pair"><b>{escape(model)}</b><div>')
        for key in ("default", "optimized"):
            f1 = scores[key]["f1_macro"]
            chart.append(
                f'<div class="series"><i style="width:{100 * f1 / ceiling:.3f}%"></i>'
                f"{number(f1)}</div>"
            )
        chart.append("</div></div>")
    st.html("".join(chart))


def show():
    data = json.loads(Path(__file__).with_name("experiments.json").read_text())
    heading(
        "ML Experiments",
        "Civil Comments · Offline text classification benchmarks",
        "T8.1 study",
    )
    stats(
        [("Total comments", f"{data['rows']:,}")]
        + [(name.title(), f"{size:,}") for name, size in data["sizes"].items()]
    )
    with st.container(key="card_compare"):
        section("Macro F1 by threshold", "bar_chart")
        split = (
            st.segmented_control(
                "Evaluation split",
                list(data["results"]),
                default="Validation",
                label_visibility="collapsed",
            )
            or "Validation"
        )
        models = data["results"][split]
        if split == "Original T8":
            st.warning(
                f"T8 validation. {data['old_validation_overlap_rows']} rows overlap "
                "with training. Compare thresholds within this split only."
            )
        elif split == "Held-out test":
            st.caption(
                "Grouped test split with thresholds fixed on validation. "
                "Only standard TF-IDF and fresh BERT were tested."
            )
        else:
            st.caption("Grouped validation. Thresholds were tuned on these rows.")
        # One scale across the three views, including future refreshed exports.
        maximum = max(
            scores["f1_macro"]
            for split_data in data["results"].values()
            for model in split_data.values()
            for scores in model.values()
        )
        comparison(models, ceiling=max(0.5, maximum))
        table(
            [
                "Model",
                "Thresholds",
                "Macro F1",
                "Micro F1",
                "ROC AUC",
                "Avg. precision",
            ],
            [
                [
                    name,
                    key.title(),
                    *[
                        number(scores[field])
                        for field in (
                            "f1_macro",
                            "f1_micro",
                            "roc_auc_macro",
                            "average_precision_macro",
                        )
                    ],
                ]
                for name, model in models.items()
                for key, scores in model.items()
            ],
        )
        st.caption(
            "ROC AUC and average precision are macro averages. "
            "Real demo mode uses the original T8 text model, CLIP and weighted fusion. "
            "These text-only experiments do not change its decisions."
        )
    with st.container(key="card_metrics"):
        section("Per-category performance", "analytics")
        left, right = st.columns([2, 1])
        name = left.selectbox("Classifier", list(models))
        key = right.selectbox(
            "Thresholds", ["optimized", "default"], format_func=str.title
        )
        metrics = models[name][key]["per_category"]
        table(
            ["Category", "Threshold", "Precision", "Recall", "F1", "Positives"],
            [
                [
                    CATEGORIES[k],
                    *[
                        number(row[field])
                        for field in ("threshold", "precision", "recall", "f1")
                    ],
                    row["positive"],
                ]
                for k, row in metrics.items()
            ],
        )
        st.caption(
            "A dash means undefined precision. With only 11–20 test positives in three "
            "categories, a few examples can shift the best threshold substantially."
        )
    with st.container(key="card_audit"):
        section("Dataset audit", "dataset")
        proxies = {
            "hate_speech": "identity_attack",
            "harassment": "insult",
            "nsfw": "sexual_explicit",
            "violence": "threat",
        }
        table(
            ["Category", "Proxy label", "Positives", "Prevalence"],
            [
                [
                    CATEGORIES[k],
                    proxies[k],
                    f"{row['positive']:,}",
                    f"{row['prevalence']:.3%}",
                ]
                for k, row in data["classes"].items()
            ],
        )
        st.write(
            "Three categories occur in fewer than 0.5% of comments. Labels use a 0.5 "
            "annotation cutoff. A threat may be nonphysical and a single insult cannot "
            "establish repeated harassment."
        )
        st.write(
            f"{data['exact_duplicate_rows']} extra exact duplicates · "
            f"{data['normalized_duplicate_rows']} extra normalized duplicates · "
            f"{data['duplicate_groups']} repeated groups · "
            f"{data['conflicting_groups']} conflicting groups"
        )
        st.caption(
            f"T8.1 normalized group overlap: {data['normalized_group_overlap']}. "
            "All copies of each normalized comment stayed in one split."
        )
