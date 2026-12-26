"""
app.py — Lean Streamlit entrypoint for ExecutionOps.

UI pages are organized under `ui/`:
  - ui/styles.py               Theme CSS and badge helpers
  - ui/auth_panel.py           RBAC sidebar session widget (Viewer/Operator/Approver)
  - ui/core_views.py           Original 9 operational triage & explorer pages
  - ui/intelligence_views.py   Explainability, KB/Runbooks, Correlation, Dependency Graph, Simulator
  - ui/remediation_view.py     Controlled 7-stage HITL remediation & rollback simulation
  - ui/analytics_eval_views.py Operational analytics (MTTD/MTTA/MTTR), AI Eval, Telemetry Ingestion

Run: streamlit run app.py
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).parent))

from src import __version__
from src.auth import ensure_users_table
from src.database import DEFAULT_DB_PATH, initialize_database, reset_demo_data
from src.migrations import run_migrations
from src.sample_data import load_sample_data
from ui.analytics_eval_views import (
    render_ai_eval_view,
    render_operational_analytics_view,
    render_telemetry_ingest_view,
)
from ui.auth_panel import render_auth_sidebar
from ui.core_views import render_core_page
from ui.intelligence_views import (
    render_correlation_view,
    render_dependencies_view,
    render_explainability_view,
    render_kb_view,
    render_simulator_view,
)
from ui.remediation_view import render_hitl_remediation_view
from ui.styles import inject_theme

st.set_page_config(
    page_title="ExecutionOps — Incident Intelligence",
    page_icon="🔧",
    layout="wide",
    initial_sidebar_state="expanded",
)

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)
inject_theme()


@st.cache_resource
def startup() -> bool:
    """Initialize SQLite schema, migrations, demo RBAC users, and sample incidents once."""
    initialize_database(DEFAULT_DB_PATH)
    ensure_users_table(DEFAULT_DB_PATH)
    run_migrations(database_url=f"sqlite:///{DEFAULT_DB_PATH.as_posix()}")
    load_sample_data()
    logger.info("ExecutionOps startup complete.")
    return True


startup()

PAGES = [
    "⚡ Quick Incident Explanation",
    "📝 Detailed Incident Analysis",
    "🧠 Explainability Panel",
    "📚 Historical KB & Runbooks",
    "🔗 Incident Correlation",
    "🕸 Service Dependency Graph",
    "🎮 Incident Replay Simulator",
    "🛡️ HITL Remediation Workflow",
    "📡 Webhook & Telemetry Ingest",
    "📊 Executive Overview",
    "🔍 Incident Explorer",
    "📋 Incident Details",
    "🛠 Remediation Center",
    "📈 Operational Analytics",
    "🧪 AI Reliability & Evaluation",
    "📈 Audit & Analytics",
    "🤖 Anomaly Detection",
    "ℹ️ System Information",
]

if "nav_page" not in st.session_state:
    st.session_state["nav_page"] = PAGES[0]

with st.sidebar:
    st.markdown("## 🔧 ExecutionOps")
    st.caption(f"AI-Assisted Incident Intelligence · v{__version__}")
    st.divider()

    selected_idx = PAGES.index(st.session_state["nav_page"]) if st.session_state["nav_page"] in PAGES else 0
    page = st.radio("Navigate", PAGES, index=selected_idx, label_visibility="collapsed", key="main_navigation_radio")
    st.session_state["nav_page"] = page

    st.divider()
    current_user = render_auth_sidebar()
    st.caption("⚠️ All incident telemetry and simulations use synthetic demo data.")

    with st.expander("🔄 Demo Controls", expanded=False):
        if st.button("Reset Demo Data", type="secondary", key="sidebar_reset"):
            reset_demo_data()
            load_sample_data()
            st.cache_resource.clear()
            st.success("Demo data reset complete.")
            st.rerun()

if page == "🧠 Explainability Panel":
    render_explainability_view()
elif page == "📚 Historical KB & Runbooks":
    render_kb_view()
elif page == "🔗 Incident Correlation":
    render_correlation_view()
elif page == "🕸 Service Dependency Graph":
    render_dependencies_view()
elif page == "🎮 Incident Replay Simulator":
    render_simulator_view(current_user)
elif page == "🛡️ HITL Remediation Workflow":
    render_hitl_remediation_view(current_user)
elif page == "📡 Webhook & Telemetry Ingest":
    render_telemetry_ingest_view(current_user)
elif page == "📈 Operational Analytics":
    render_operational_analytics_view()
elif page == "🧪 AI Reliability & Evaluation":
    render_ai_eval_view()
else:
    render_core_page(page)
