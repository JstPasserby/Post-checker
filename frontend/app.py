"""Streamlit entry point for the Post Checker dashboard."""

import os
from pathlib import Path

import experiments
import review
import streamlit as st
from api_client import VERSION, APIError, Client
from ui import CATEGORIES, art, heading, section, stats, table

st.set_page_config(
    page_title="Post Checker",
    page_icon=":material/verified_user:",
    layout="wide",
    initial_sidebar_state="expanded",
)
st.html(Path(__file__).with_name("style.css"))
PAGES = {
    "Check a Post": "add_photo_alternate",
    "Moderation History": "history",
    "ML Experiments": "bar_chart",
    "Model Lifecycle": "account_tree",
}


def navigation():
    current = st.session_state.setdefault("page", "Check a Post")

    def select(page):
        st.session_state.page = page

    with st.sidebar:
        st.html(f"""<div class="brand">{art("brand")}<b>Post Checker</b></div>
          <div class="tagline">Multimodal Content Moderation</div>""")
        for page, icon in PAGES.items():
            if page in ("Check a Post", "ML Experiments"):
                label = "Workspace" if page == "Check a Post" else "Machine learning"
                st.html(f'<div class="overline">{label}</div>')
            st.button(
                page,
                key="nav_" + icon,
                icon=f":material/{icon}:",
                type="primary" if current == page else "secondary",
                width="stretch",
                on_click=select,
                args=(page,),
            )
    return current


def services(api):
    status = []
    for ml in (False, True):
        try:
            status.append(api.ready(ml))
        except APIError:
            status.append(False)
    with st.sidebar:
        lines = []
        for service, ok in zip(("Moderation API", "ML service"), status):
            state = "Ready" if ok else "Offline"
            lines.append(f'<div>{service}<span class="{state}">{state}</span></div>')
        st.html(
            '<div class="services"><b>Service status</b>' + "".join(lines) + "</div>"
        )
    return all(status)


def lifecycle(api):
    heading(
        "Model Lifecycle", "Inspect serving status and registered bundles.", "Read only"
    )
    with st.spinner("Reading the model registry…"):
        info = api.request("/model-info", ml=True)
        models = api.request("/models", ml=True, params={"limit": 200})
    with st.container(key="card_champion"):
        section("Current champion", "verified")
        champion = info["champion"]
        if champion:
            st.code(champion["version"], language=None)
            stats(
                [
                    (title, f"{champion['metrics'][key]:.4f}")
                    for key, title in [
                        ("f1_macro", "Macro F1"),
                        ("precision", "Precision"),
                        ("recall", "Recall"),
                        ("auc", "ROC AUC"),
                    ]
                ]
            )
            if champion["version"] == VERSION:
                st.caption(
                    "Original T8 text validation metrics. The combined experimental "
                    "model is unsuitable for automatic enforcement."
                )
        else:
            st.info("No champion registered. The service is in degraded mode.")
        st.write(
            "Categories · "
            + ", ".join(CATEGORIES.get(c, c) for c in info["categories"])
        )
    with st.container(key="card_registry"):
        section("Model registry", "inventory_2")
        if models["items"]:
            table(
                ["Bundle", "Stage", "Registered (UTC)", "Macro F1", "ROC AUC"],
                [
                    [
                        m["version"],
                        m["stage"],
                        m["registered_at"][:19].replace("T", " "),
                        f"{m['metrics']['f1_macro']:.4f}",
                        f"{m['metrics']['auc']:.4f}",
                    ]
                    for m in models["items"]
                ],
            )
            if models["next_cursor"]:
                st.caption("Showing the first 200 versions.")
        else:
            st.caption("This registry is empty.")
        if os.getenv("DEMO_MODE") in ("stub", "real"):
            st.caption("Isolated demo registry. Primary candidates are excluded.")
    with st.container(key="card_drift"):
        section("Drift monitoring", "monitoring")
        st.write(
            "Architecture overview · The worker measures the share of incorrect "
            "decisions in feedback. A threshold breach triggers stub training. "
            "An administrator reviews candidates before promotion."
        )
        st.caption("Live drift reports are unavailable through the published API.")


def main():
    page = navigation()
    api = Client()
    try:
        ready = services(api)
        if page == "ML Experiments":
            experiments.show()
        elif page == "Model Lifecycle":
            lifecycle(api)
        elif page == "Moderation History":
            review.history(api)
        else:
            mode = os.getenv("DEMO_MODE", "unknown")
            if mode == "real" and ready:
                info = api.request("/model-info", ml=True)
                if (info["champion"] or {}).get("version") != VERSION or info[
                    "degraded"
                ]:
                    st.error("Real inference requires the isolated bundle B champion.")
                    ready = False
            review.show(
                api, mode if mode in ("real", "stub") and ready else "unknown", ready
            )
    except APIError as exc:
        st.error(str(exc))
        st.button("Retry")
    finally:
        api.close()


main()
