"""Shared CSS and HTML badge helpers for ExecutionOps Streamlit UI."""

from __future__ import annotations

import streamlit as st

DARK_THEME_CSS = """
<style>
body, [data-testid="stAppViewContainer"] {
    background-color: #0d1117;
    color: #e8ecf4;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
}
[data-testid="stSidebar"] {
    background-color: #161b22;
    border-right: 1px solid #30363d;
}
.metric-card {
    background: #161b22;
    border: 1px solid #30363d;
    border-radius: 10px;
    padding: 16px 20px;
    margin-bottom: 12px;
}
.metric-card h3 { color: #8b949e; font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.05em; margin: 0 0 6px 0; }
.metric-card .val { font-size: 1.9rem; font-weight: 700; color: #e8ecf4; line-height: 1.1; }
.badge { display: inline-block; padding: 2px 9px; border-radius: 12px; font-size: 0.75rem; font-weight: 600; }
.badge-critical { background: #3d1519; color: #ff7b72; border: 1px solid #6e222a; }
.badge-high     { background: #3c2414; color: #ffa657; border: 1px solid #6d3b17; }
.badge-medium   { background: #352b0d; color: #e3b341; border: 1px solid #5f4c13; }
.badge-low      { background: #122d1f; color: #56d364; border: 1px solid #1f4f36; }
.badge-open     { background: #172a45; color: #79c0ff; border: 1px solid #264a7a; }
.badge-demo     { background: #21262d; color: #8b949e; border: 1px solid #30363d; }
.badge-user     { background: #1c2c24; color: #56d364; border: 1px solid #2b4f3a; }
.explanation-box {
    background: #161b22;
    border: 1px solid #30363d;
    border-left: 4px solid #58a6ff;
    border-radius: 8px;
    padding: 16px 20px;
    margin: 12px 0;
}
.sim-banner {
    background: #2b2111;
    border: 1px solid #9e6a03;
    border-radius: 8px;
    padding: 8px 14px;
    font-size: 0.82rem;
    color: #e3b341;
    margin-bottom: 14px;
}
</style>
"""


def inject_theme() -> None:
    st.markdown(DARK_THEME_CSS, unsafe_allow_html=True)


def severity_badge(sev: str) -> str:
    cls = {"Critical": "critical", "High": "high", "Medium": "medium", "Low": "low"}.get(sev, "demo")
    return f'<span class="badge badge-{cls}">{sev}</span>'


def status_badge(status: str) -> str:
    cls = {
        "Open": "open",
        "Investigating": "medium",
        "Awaiting Approval": "high",
        "Approved": "low",
        "Resolved": "low",
        "Closed": "demo",
    }.get(status, "demo")
    return f'<span class="badge badge-{cls}">{status}</span>'


def risk_badge(level: str) -> str:
    return severity_badge(level)


def source_badge(is_demo: int) -> str:
    if int(is_demo) == 1:
        return '<span class="badge badge-demo">Simulated Demo</span>'
    return '<span class="badge badge-user">User Created</span>'
