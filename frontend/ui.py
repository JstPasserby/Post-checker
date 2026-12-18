"""Shared presentation helpers. Escape API values before including them in HTML."""

from base64 import b64encode
from html import escape
from pathlib import Path

import streamlit as st

CATEGORIES = {
    "hate_speech": "Hate Speech",
    "harassment": "Harassment",
    "nsfw": "NSFW",
    "violence": "Violence",
}
ACTIONS = {"ALLOW": "Allow", "FLAG_FOR_REVIEW": "Flag for review", "BLOCK": "Block"}
MODES = {
    "real": "Real inference",
    "stub": "Deterministic stub",
    "unknown": "Mode unverified",
}


def heading(title, subtitle, label):
    st.html(
        f'<div class="page-head"><div><h1>{title}</h1><p>{subtitle}</p></div>'
        f'<span class="badge">{label}</span></div>'
    )


def section(name, icon):
    st.markdown(f"### :material/{icon}: {name}")


def table(headers, rows):
    parts = ['<div class="grid-wrap"><table class="grid"><thead><tr>']
    parts.extend(f"<th>{escape(h)}</th>" for h in headers)
    parts.append("</tr></thead><tbody>")
    for row in rows:
        parts.append("<tr>")
        parts.extend(f"<td>{escape(str(value))}</td>" for value in row)
        parts.append("</tr>")
    st.html("".join(parts) + "</tbody></table></div>")


def stats(items):
    cards = "".join(
        f"<div><span>{escape(name)}</span><strong>{escape(value)}</strong></div>"
        for name, value in items
    )
    st.html(f'<div class="stats">{cards}</div>')


def art(name):
    data = b64encode(Path(__file__).with_name(name + ".svg").read_bytes()).decode()
    return f'<img alt="" src="data:image/svg+xml;base64,{data}">'
