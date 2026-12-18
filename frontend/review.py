import re
from base64 import b64encode
from hashlib import sha256
from html import escape
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import streamlit as st
from api_client import VERSION, APIError, Submission, signal_mode
from PIL import Image
from ui import ACTIONS, CATEGORIES, MODES, art, heading, section, table

ROOT = Path(__file__).parent
state = st.session_state


def reset(sample=False):
    state.image = (ROOT / "sample.png").read_bytes() if sample else None
    state.draft = "A sailboat on a quiet lake at sunset." if sample else ""
    state.caption = state.draft
    state.pop("submission", None)
    remove_upload(keep=sample)


def remove_upload(keep=False):
    state.upload_id = state.get("upload_id", 0) + 1
    if not keep:
        state.image = None


def check_image(data):
    if not data or len(data) > 10 * 1024**2:
        raise ValueError("Choose a nonempty image up to 10 MiB.")
    try:
        with Image.open(BytesIO(data), formats=["JPEG", "PNG"]) as image:
            mime = Image.MIME[image.format]
            image.verify()
        with Image.open(BytesIO(data)) as image:
            image.thumbnail((1200, 700))
            return mime, image.convert("RGB")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ValueError("Choose a valid JPEG or PNG image.") from None


def input_panel(api, ready):
    section("Post input", "edit_square")
    data = state.get("image")
    preview = None
    if data is None:
        file = st.file_uploader(
            "Post image",
            type=["jpg", "jpeg", "png"],
            label_visibility="collapsed",
            key=f"file_{state.get('upload_id', 0)}",
        )
        if file:
            data = file.getvalue()
    if data is not None:
        try:
            mime, preview = check_image(data)
        except ValueError as error:
            st.warning(str(error))
        else:
            if state.get("image") is None:
                state.image = data
                st.rerun()
            # Use a small preview. Send the original bytes only to uploads.
            thumbnail = BytesIO()
            preview.save(thumbnail, format="JPEG", quality=90)
            encoded = b64encode(thumbnail.getvalue()).decode()
            st.html(
                '<img class="preview" alt="Post preview" '
                f'src="data:image/jpeg;base64,{encoded}">'
            )
            st.button(
                "Change image",
                icon=":material/swap_horiz:",
                on_click=remove_upload,
                key="change",
            )
    else:
        with st.container(key="sample"):
            thumb, label, button = st.columns(
                [1.3, 2.1, 2.1], vertical_alignment="center", gap="small"
            )
            thumb.image(str(ROOT / "sample.png"), width="stretch")
            label.html('<div class="small-label">Lake at sunset</div>')
            button.button(
                "Try sample", key="try", on_click=reset, args=(True,), width="stretch"
            )
    state.setdefault("caption", state.get("draft", ""))
    caption = st.text_area(
        "Caption",
        height=108,
        placeholder="Write a caption for your post…",
        key="caption",
    )
    state.draft = caption
    st.html(f'<div class="count">{len(caption):,} characters</div>')
    primary, clear = st.columns([2.4, 1])
    submit = primary.button(
        "Analyze Post",
        icon=":material/frame_inspect:",
        type="primary",
        width="stretch",
        disabled=not ready,
    )
    clear.button("Clear", key="clear", on_click=reset, width="stretch")
    if preview is None or not caption.strip():
        if submit:
            st.warning("Add a JPEG or PNG image and a nonempty caption.")
        return
    digest = sha256(data).hexdigest()
    attempt = state.get("submission")
    if not attempt or (attempt.digest, attempt.caption) != (digest, caption):
        if not submit:
            return
        attempt = state.submission = Submission(digest, caption)
    if submit:
        with st.spinner("Analyzing the image and caption…"):
            try:
                attempt.analyze(api, data, mime)
            except APIError as exc:
                st.error(str(exc))
                st.caption("Select Analyze Post with unchanged inputs to retry.")
    return attempt


def feedback(api, case):
    case_id = case["case_id"]
    section("Decision feedback", "rate_review")
    if case_id in state.setdefault("sent", {}):
        st.success("Feedback recorded. Thank you for reviewing this decision.")
        return
    choice = st.radio(
        "Was this decision correct?",
        ["Correct", "Incorrect"],
        index=None,
        key="correct" + case_id,
        horizontal=True,
    )
    if not choice:
        return
    action = category = None
    if choice == "Incorrect":
        left, right = st.columns(2)
        action = left.selectbox(
            "Correct action",
            list(ACTIONS),
            index=None,
            format_func=ACTIONS.get,
            key="action" + case_id,
            placeholder="Optional",
        )
        category = right.selectbox(
            "Correct category",
            list(CATEGORIES),
            index=None,
            format_func=CATEGORIES.get,
            key="category" + case_id,
            placeholder="Optional",
        )
    comment = st.text_input("Comment (optional)", key="note" + case_id)
    if st.button("Submit feedback", key="send" + case_id):
        body = dict(
            case_id=case_id,
            is_correct=choice == "Correct",
            corrected_action=action,
            corrected_category=category,
            comment=comment.strip() or None,
        )
        keys = state.setdefault("feedback_keys", {})
        key = keys.setdefault(tuple(body.values()), str(uuid4()))
        with st.spinner("Saving feedback…"):
            try:
                state.sent[case_id] = api.request("/feedback", key=key, json=body)
            except APIError as exc:
                st.error(str(exc))
                return
        st.rerun()


def render_case(case, seconds=None):
    decision = case["decision"]
    assessment = case["assessment"]
    if decision:
        action = decision["action"]
        reason = decision["reason"]
        match = re.fullmatch(
            r"Score (\S+) (meets|is below) (block|review) threshold (\S+)", reason
        )
        if match and decision["primary_category"] in CATEGORIES:
            score, relation, kind, threshold = match.groups()
            category = CATEGORIES[decision["primary_category"]]
            reason = (
                f"{category} score ({float(score):.3f}) {relation} "
                f"the {kind} threshold of {threshold}."
            )
        st.html(
            f'<div class="decision {escape(action)}"><strong>{ACTIONS[action]}</strong>'
            f"<div>{escape(reason)}</div></div>"
        )
    else:
        st.info(f"Case status · {case['status']}")
    if assessment:
        scores = {s["category"]: s["score"] for s in assessment["signals"]}
        rows = []
        for key, label in CATEGORIES.items():
            if key in scores:
                score = scores[key]
                rows.append(
                    f'<div class="score"><span>{label}</span>'
                    f'<div><i style="width:{score * 100:.3f}%"></i></div>'
                    f"<b>{score:.3f}</b></div>"
                )
        st.html(
            '<div class="scores"><b>Model scores</b>'
            + "".join(rows)
            + "<small>Scores range from 0 to 1 and are uncalibrated.</small></div>"
        )
    fields = {"Case ID": case["case_id"]}
    if assessment:
        fields["Bundle"] = assessment["model_bundle_version"]
        fields["Inference"] = MODES[signal_mode(case)]
    if seconds is not None:
        fields["Request time"] = f"{seconds:.2f} s"
    st.html(
        '<div class="details">'
        + "".join(f"<div><span>{k}</span>{escape(v)}</div>" for k, v in fields.items())
        + "</div>"
    )
    with st.expander("Technical details"):
        st.json(
            {
                key: case[key]
                for key in ("case_id", "status", "decision", "assessment", "feedback")
            }
        )


def show(api, mode, ready):
    heading(
        "Check a Post",
        "Analyze an image and caption against the moderation policy.",
        MODES[mode],
    )
    if mode == "real":
        st.html(
            '<div class="notice"><b>Experimental model</b> · '
            "Unsuitable for automatic enforcement. "
            "Review each decision before acting.</div>"
        )
    if not ready:
        st.error(
            "Analysis is paused. Check the demo services and credentials, then refresh."
        )
        st.button("Refresh status")
    left, right = st.columns(2, gap="medium")
    with left, st.container(key="card_input"):
        attempt = input_panel(api, ready)
    with right, st.container(key="card_result"):
        section("Moderation result", "fact_check")
        if not attempt or not attempt.result:
            st.html(
                '<div class="empty">'
                + art("empty")
                + "<strong>Ready for analysis</strong>"
                "<p>Add an image and caption, then select<br>Analyze Post to see the "
                "decision and scores.</p></div>"
            )
            return
        case = attempt.result
        actual = signal_mode(case)
        if mode != "unknown" and (
            actual != mode
            or (
                mode == "real" and case["assessment"]["model_bundle_version"] != VERSION
            )
        ):
            st.error(f"Unexpected mode ({MODES[actual]}). Check demo settings.")
            return
        if actual == "real" and mode == "unknown":
            st.warning("Experimental model. Unsuitable for automatic enforcement.")
        render_case(case, attempt.seconds)
        feedback(api, case)


def history(api):
    heading(
        "Moderation History",
        "Review recent cases and moderator feedback.",
        "Case records",
    )
    with st.spinner("Fetching recent cases…"):
        cases, truncated = api.recent()

    with st.container(key="card_history"):
        left, right = st.columns([3, 1], vertical_alignment="bottom")
        choice = left.selectbox(
            "Decision filter", ["All decisions", *ACTIONS.values(), "Undecided"]
        )
        right.button("Refresh", width="stretch")
        st.caption(
            "Latest 20 cases by creation time"
            + (" within 1,000 scanned records." if truncated else ".")
        )

        def label(row):
            return ACTIONS.get((row["decision"] or {}).get("action"), "Undecided")

        rows = {
            row["case_id"]: row
            for row in cases
            if choice == "All decisions" or label(row) == choice
        }
        if not rows:
            st.info("No matching cases yet.")
            return
        table(
            ["Case", "Created (UTC)", "Decision", "Inference", "Feedback"],
            [
                [
                    key[:8],
                    row["created_at"][:19].replace("T", " "),
                    label(row),
                    MODES[signal_mode(row)],
                    "Recorded" if row["feedback"] else "Pending",
                ]
                for key, row in rows.items()
            ],
        )
    with st.container(key="card_inspect"):
        case_id = st.selectbox("Inspect case", list(rows))
        case = rows[case_id]
        if signal_mode(case) == "real":
            st.caption("Experimental model. Unsuitable for automatic enforcement.")
        render_case(case)
        for item in case["feedback"]:
            st.write(
                "Marked correct" if item["is_correct"] else "Marked incorrect",
                "·",
                item["created_at"],
            )
