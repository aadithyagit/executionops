"""
app.py — ExecutionOps AI-Powered Incident Intelligence Platform.

Two Primary Operational Modes:
  Mode A: ⚡ Quick Incident Explanation (Immediate NLU triage from free-form text)
  Mode B: 📝 Detailed Incident Analysis (Multi-metric deep dive, dynamic risk scoring, SQLite persistence)

Navigation Sections:
  1. ⚡ Quick Incident Explanation (Mode A)
  2. 📝 Detailed Incident Analysis (Mode B)
  3. 📊 Executive Overview
  4. 🔍 Incident Explorer
  5. 📋 Incident Details
  6. 🛠 Remediation Center
  7. 📈 Audit & Analytics
  8. 🤖 Anomaly Detection
  9. ℹ️ System Information

Run: streamlit run app.py
"""

from __future__ import annotations

import logging
import os
import sys
import uuid
from datetime import datetime
from io import StringIO
from pathlib import Path
from typing import Optional

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# Make sure src/ is importable when running from repo root
sys.path.insert(0, str(Path(__file__).parent))

from src import __version__
from src.database import (
    DEFAULT_DB_PATH,
    compute_mean_time_to_resolution,
    get_all_approvals,
    get_all_audit_events,
    get_all_incidents,
    get_approvals_for_incident,
    get_audit_events_for_incident,
    get_distinct_applications,
    get_incident_by_id,
    get_incident_counts_by_severity,
    get_incident_counts_by_status,
    get_pending_recommendations,
    get_recommendations_for_incident,
    get_status_history,
    initialize_database,
    insert_approval,
    insert_audit_event,
    insert_incident,
    insert_recommendation,
    insert_status_history,
    reset_demo_data,
    search_incidents,
    update_incident,
    update_recommendation_status,
)
from src.llm_integration import get_llm_explanation, get_provider_name, is_llm_available
from src.models import (
    ApprovalRecord,
    AuditEvent,
    Incident,
    IncidentStatus,
    RiskLevel,
    Severity,
    StatusHistory,
    VALID_TRANSITIONS,
    is_valid_transition,
)
from src.nlu import (
    CATEGORIES,
    analyze_natural_language,
    is_vague_input,
)
from src.recommendations import generate_recommendations
from src.risk_scoring import calculate_risk_score, score_incident
from src.root_cause import analyze_root_cause
from src.sample_data import load_sample_data

# ---------------------------------------------------------------------------
# Streamlit page configuration
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="ExecutionOps — Incident Intelligence",
    page_icon="🔧",
    layout="wide",
    initial_sidebar_state="expanded",
)

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Custom CSS for dark enterprise feel
# ---------------------------------------------------------------------------

st.markdown("""
<style>
/* Main typography and colors */
body, [data-testid="stAppViewContainer"] {
    background-color: #0d1117;
    color: #e8ecf4;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
}

[data-testid="stSidebar"] {
    background-color: #161b22;
    border-right: 1px solid #30363d;
}

/* Metric card styling */
div[data-testid="stMetric"] {
    background: #161b22;
    border: 1px solid #30363d;
    border-radius: 8px;
    padding: 0.85rem 1rem;
    box-shadow: 0 1px 3px rgba(0,0,0,0.3);
}

div[data-testid="stMetric"]:hover {
    border-color: #4b5563;
}

/* Badge helpers */
.badge-critical { background:#7f1d1d; color:#fca5a5; padding:2px 10px; border-radius:99px; font-weight:600; font-size:0.75rem; }
.badge-high     { background:#7c2d12; color:#fdba74; padding:2px 10px; border-radius:99px; font-weight:600; font-size:0.75rem; }
.badge-medium   { background:#78350f; color:#fde047; padding:2px 10px; border-radius:99px; font-weight:600; font-size:0.75rem; }
.badge-low      { background:#14532d; color:#86efac; padding:2px 10px; border-radius:99px; font-weight:600; font-size:0.75rem; }

.status-open           { background:#1e3a5f; color:#93c5fd; padding:2px 10px; border-radius:99px; font-size:0.75rem; }
.status-investigating  { background:#451a03; color:#fcd34d; padding:2px 10px; border-radius:99px; font-size:0.75rem; }
.status-awaiting       { background:#431407; color:#fdba74; padding:2px 10px; border-radius:99px; font-size:0.75rem; }
.status-approved       { background:#064e3b; color:#6ee7b7; padding:2px 10px; border-radius:99px; font-size:0.75rem; }
.status-resolved       { background:#14532d; color:#86efac; padding:2px 10px; border-radius:99px; font-size:0.75rem; }
.status-closed         { background:#1f2937; color:#9ca3af; padding:2px 10px; border-radius:99px; font-size:0.75rem; }

.tag-demo { background: #3730a3; color: #c7d2fe; padding: 2px 8px; border-radius: 4px; font-size: 0.7rem; font-weight: 600; }
.tag-user { background: #065f46; color: #a7f3d0; padding: 2px 8px; border-radius: 4px; font-size: 0.7rem; font-weight: 600; }

.section-header { border-left: 3px solid #6366f1; padding-left: 0.75rem; margin: 1.5rem 0 1rem; }
.disclaimer { background: #161b22; border: 1px solid #30363d; border-radius: 8px; padding: 0.75rem 1rem; color: #9ca3af; font-size: 0.8rem; }
.analysis-box { background: #161b22; border: 1px solid #30363d; border-radius: 8px; padding: 1.25rem; margin-bottom: 1rem; }
.card-header { font-size: 1.05rem; font-weight: 600; color: #f3f4f6; margin-bottom: 0.5rem; display: flex; align-items: center; gap: 0.5rem; }

.stButton > button {
    border-radius: 8px;
    font-weight: 500;
    transition: all 0.2s;
}
</style>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Startup initialization
# ---------------------------------------------------------------------------

@st.cache_resource
def startup():
    """Initialize DB and load sample data exactly once per session."""
    initialize_database()
    load_sample_data()
    logger.info("ExecutionOps startup complete.")
    return True

startup()

# ---------------------------------------------------------------------------
# Color helpers
# ---------------------------------------------------------------------------

SEVERITY_COLORS = {
    "Critical": "#dc2626",
    "High": "#ea580c",
    "Medium": "#d97706",
    "Low": "#16a34a",
}

STATUS_COLORS = {
    "Open": "#60a5fa",
    "Investigating": "#fbbf24",
    "Awaiting Approval": "#fb923c",
    "Approved": "#4ade80",
    "Resolved": "#86efac",
    "Closed": "#9ca3af",
}

def severity_badge(sev: str) -> str:
    css = {"Critical": "badge-critical", "High": "badge-high", "Medium": "badge-medium", "Low": "badge-low"}
    badge_cls = css.get(sev, "badge-low")
    return f'<span class="{badge_cls}">{sev}</span>'

def status_badge(status: str) -> str:
    css = {
        "Open": "status-open",
        "Investigating": "status-investigating",
        "Awaiting Approval": "status-awaiting",
        "Approved": "status-approved",
        "Resolved": "status-resolved",
        "Closed": "status-closed",
    }
    badge_cls = css.get(status, "status-closed")
    return f'<span class="{badge_cls}">{status}</span>'

def risk_badge(level: str) -> str:
    return severity_badge(level)

def source_badge(is_demo: int) -> str:
    if is_demo:
        return '<span class="tag-demo">SIMULATED DEMO</span>'
    return '<span class="tag-user">USER CREATED</span>'

# ---------------------------------------------------------------------------
# Sidebar navigation
# ---------------------------------------------------------------------------

PAGES = [
    "⚡ Quick Incident Explanation",
    "📝 Detailed Incident Analysis",
    "📊 Executive Overview",
    "🔍 Incident Explorer",
    "📋 Incident Details",
    "🛠 Remediation Center",
    "📈 Audit & Analytics",
    "🤖 Anomaly Detection",
    "ℹ️ System Information",
]

# Support dynamic navigation redirection across pages
if "nav_page" not in st.session_state:
    st.session_state["nav_page"] = PAGES[0]

with st.sidebar:
    st.markdown("## 🔧 ExecutionOps")
    st.caption(f"Incident Intelligence Platform · v{__version__}")
    st.divider()

    selected_page_index = PAGES.index(st.session_state["nav_page"]) if st.session_state["nav_page"] in PAGES else 0
    page = st.radio(
        "Navigate",
        PAGES,
        index=selected_page_index,
        label_visibility="collapsed",
        key="main_navigation_radio",
    )
    # Sync navigation state
    st.session_state["nav_page"] = page

    st.divider()
    st.caption("⚠️ All incident telemetry on this platform is simulated for demonstration.")

    with st.expander("🔄 Demo Controls", expanded=False):
        if st.button("Reset Demo Data", type="secondary", key="sidebar_reset"):
            reset_demo_data()
            load_sample_data()
            st.cache_resource.clear()
            st.success("Demo data reset complete.")
            st.rerun()


# ===========================================================================
# PAGE 1: Mode A — Quick Incident Explanation
# ===========================================================================

if page == "⚡ Quick Incident Explanation":
    st.title("⚡ Quick Incident Explanation")
    st.caption(
        "Explain any software or infrastructure problem in ordinary words. "
        "No exact keywords, metrics, or technical terminology required."
    )

    # 1. Editable Example Problems
    st.markdown("#### 💡 Or choose an editable example problem:")
    example_templates = {
        "— Select an example template —": "",
        "Payment API Latency": "My website is taking forever to load and payments are failing intermittently during checkout.",
        "Authentication Failures": "Users are unable to log in, receiving 401 unauthorized errors across all accounts.",
        "Database Pool Saturation": "The database connection pool is exhausted and API latency has increased, but CPU usage is normal.",
        "Application Crash (500)": "The application keeps crashing with internal server error 500 right after the recent deployment.",
        "Scheduled Pipeline Failure": "Our scheduled nightly ETL data pipeline aborted with missing records and executor timeout.",
        "Negation & Contradiction Test": "The database seems fine and CPU is normal, but the API is slow.",
        "Vague Description Test": "Something is wrong with my application.",
    }

    ex_choice = st.selectbox(
        "Example templates (populates input below for editing):",
        options=list(example_templates.keys()),
        key="example_selector",
    )

    if ex_choice and ex_choice != "— Select an example template —":
        st.session_state["quick_desc_input"] = example_templates[ex_choice]

    # 2. Main Input Area
    st.markdown("### What problem are you experiencing?")
    user_input = st.text_area(
        "Describe the symptoms, observations, or what users are seeing:",
        value=st.session_state.get("quick_desc_input", ""),
        height=130,
        placeholder="e.g. My website is taking forever to load and users are getting 504 gateway timeout errors...",
        key="quick_desc_input",
    )

    btn_col1, btn_col2, btn_col3 = st.columns([2, 1, 4])
    with btn_col1:
        explain_clicked = st.button("🔍 Explain Problem", type="primary", use_container_width=True)
    with btn_col2:
        if st.button("Clear", use_container_width=True):
            st.session_state["quick_desc_input"] = ""
            st.session_state.pop("last_nlu_result", None)
            st.rerun()

    # Trigger analysis on click or maintain last result
    if explain_clicked:
        if not user_input.strip():
            st.warning("Please enter a description of the problem before analyzing.")
        else:
            with st.spinner("Analyzing signals across natural language layers…"):
                nlu_result = analyze_natural_language(user_input.strip())
                st.session_state["last_nlu_result"] = nlu_result
                st.session_state["last_nlu_input"] = user_input.strip()

    # Display Analysis Results
    if "last_nlu_result" in st.session_state:
        res = st.session_state["last_nlu_result"]
        analyzed_text = st.session_state.get("last_nlu_input", "")

        st.divider()
        st.markdown(f"### 📋 Immediate Operational Findings")

        # Top Banner / Headline
        if res.is_insufficient_evidence:
            st.warning(f"⚠️ **Underspecified Problem**: {res.summary}")
        else:
            st.markdown(f"""
            <div style="background:#1e293b; border-left:4px solid #6366f1; padding:1rem 1.25rem; border-radius:6px; margin-bottom:1rem;">
                <div style="font-size:1.15rem; font-weight:600; color:#f8fafc; margin-bottom:0.35rem;">
                    Identified Category: <span style="color:#a5b4fc;">{res.primary_category}</span>
                </div>
                <div style="color:#cbd5e1; font-size:0.95rem; line-height:1.5;">
                    {res.summary}
                </div>
            </div>
            """, unsafe_allow_html=True)

        # High-level Metrics Row
        m1, m2, m3 = st.columns(3)
        with m1:
            st.metric("Primary Category", res.primary_category)
        with m2:
            st.metric("Match Confidence", f"{res.confidence_label} ({res.confidence_score*100:.0f}%)")
        with m3:
            alt_count = len(res.ranked_categories)
            st.metric("Plausible Categories", f"{alt_count} identified")

        # Plausible Causes & Recommended Checks
        c_left, c_right = st.columns([1, 1])

        with c_left:
            st.markdown("#### 🔬 Plausible Root Causes")
            for idx, cause in enumerate(res.plausible_causes, 1):
                st.markdown(f"**{idx}.** {cause}")

            st.caption("ℹ️ *Hypotheses generated from observable symptoms. Not a definitive diagnosis without telemetry confirmation.*")

            # Evidence Breakdown
            st.markdown("#### 🔍 Evidence Breakdown")
            if res.supporting_evidence:
                st.markdown("**Supporting Evidence:**")
                for sup in res.supporting_evidence:
                    st.markdown(f"- ✅ {sup}")

            if res.contradictory_evidence:
                st.markdown("**Contradictory / Normal Signals Detected:**")
                for contra in res.contradictory_evidence:
                    st.markdown(f"- 🛑 {contra}")

            if res.missing_evidence:
                st.markdown("**Missing Evidence (Recommended to verify):**")
                for miss in res.missing_evidence:
                    st.markdown(f"- ❓ {miss}")

        with c_right:
            st.markdown("#### 🛠 Recommended Initial Checks")
            for idx, check in enumerate(res.recommended_checks, 1):
                st.markdown(f"**Step {idx}:** {check}")

            if res.follow_up_questions:
                st.markdown("#### ❓ Targeted Follow-Up Questions")
                st.markdown("*Answering these will narrow down the exact cause:*")
                for q in res.follow_up_questions:
                    st.markdown(f"- **{q}**")

        st.divider()

        # Action Buttons: Convert to Incident or Switch to Detailed Mode
        act_col1, act_col2, act_col3 = st.columns([2, 2, 3])

        with act_col1:
            show_create_modal = st.button("💾 Create Incident from This Analysis", type="primary", use_container_width=True)

        with act_col2:
            if st.button("📝 Switch to Detailed Analysis", use_container_width=True):
                st.session_state["detailed_desc_prefill"] = analyzed_text
                st.session_state["nav_page"] = "📝 Detailed Incident Analysis"
                st.rerun()

        # Modal / Form to confirm creating incident in SQLite
        if show_create_modal or st.session_state.get("quick_create_open", False):
            st.session_state["quick_create_open"] = True
            st.markdown('<div class="section-header"><h3>Confirm Incident Creation</h3></div>', unsafe_allow_html=True)
            st.caption("Review and confirm details. This will calculate risk and persist the record in SQLite.")

            with st.form("quick_create_incident_form"):
                q_c1, q_c2 = st.columns(2)
                with q_c1:
                    prefill_title = f"{res.primary_category} — {analyzed_text[:40]}..."
                    qc_title = st.text_input("Incident Title *", value=prefill_title)
                    qc_app = st.text_input("Application / Service *", value="Web Platform")
                    qc_env = st.selectbox("Environment", ["Production", "Staging", "Development"], index=0)
                with q_c2:
                    default_sev = "High" if res.confidence_label == "High" else "Medium"
                    qc_sev = st.selectbox("Severity", ["Critical", "High", "Medium", "Low"], index=["Critical", "High", "Medium", "Low"].index(default_sev))
                    qc_owner = st.text_input("Assigned Owner", value="oncall-engineer@executionops.demo")
                    qc_users = st.number_input("Affected Users (estimate)", min_value=0, value=250, step=50)

                qc_confirmed = st.form_submit_button("Confirm & Save Incident to Database", type="primary")

                if qc_confirmed:
                    if not qc_title.strip() or not qc_app.strip():
                        st.error("Title and Application are required.")
                    else:
                        inc_id = f"INC-{uuid.uuid4().hex[:8].upper()}"
                        # Calculate provisional risk score
                        score_res = calculate_risk_score(
                            severity=qc_sev,
                            affected_users=int(qc_users),
                            error_rate=None,
                            avg_latency_ms=None,
                            business_impact=None,
                        )

                        inc_record = {
                            "incident_id": inc_id,
                            "title": qc_title.strip(),
                            "description": analyzed_text,
                            "application": qc_app.strip(),
                            "environment": qc_env,
                            "severity": qc_sev,
                            "status": "Open",
                            "error_rate": 0.0,
                            "avg_latency_ms": 0.0,
                            "affected_users": int(qc_users),
                            "business_impact": 0.0,
                            "root_cause": res.plausible_causes[0] if res.plausible_causes else "Investigating",
                            "recommended_remediation": res.recommended_checks[0] if res.recommended_checks else "",
                            "assigned_owner": qc_owner.strip(),
                            "resolution_notes": "",
                            "risk_score": score_res.total_score,
                            "risk_level": score_res.risk_level,
                            "is_demo": 0,  # User created
                            "created_at": datetime.utcnow().isoformat(),
                            "updated_at": datetime.utcnow().isoformat(),
                        }

                        # Save incident
                        insert_incident(inc_record)

                        # Generate & save recommendations
                        recs = generate_recommendations(inc_record, inc_record["root_cause"])
                        for r in recs:
                            insert_recommendation(r.to_dict())

                        # Audit event
                        evt = AuditEvent(
                            incident_id=inc_id,
                            event_type="creation",
                            actor=qc_owner.strip(),
                            description=f"Incident created from Quick Explanation analysis: {qc_title.strip()}",
                        )
                        insert_audit_event(evt.to_dict())

                        st.session_state["quick_create_open"] = False
                        st.success(f"✅ Incident **{inc_id}** created and saved to SQLite! Risk Score: **{score_res.total_score:.1f}** ({score_res.risk_level})")
                        st.balloons()


# ===========================================================================
# PAGE 2: Mode B — Detailed Incident Analysis
# ===========================================================================

elif page == "📝 Detailed Incident Analysis":
    st.title("📝 Detailed Incident Analysis")
    st.caption("Deep telemetry analysis · Dynamic risk calculation · Missing metric disclosure · SQLite persistence")

    prefill_desc = st.session_state.get("detailed_desc_prefill", "")

    with st.form("detailed_incident_form"):
        st.markdown("#### 1. General Incident Information")
        d1, d2 = st.columns(2)
        with d1:
            det_title = st.text_input("Incident Title *", placeholder="e.g., Payment Gateway Latency Surge")
            det_app = st.text_input("Application / Service *", placeholder="e.g., Payment Service")
            det_env = st.selectbox("Environment *", ["Production", "Staging", "Development"], index=0)
        with d2:
            det_sev = st.selectbox("Severity Classification *", ["Critical", "High", "Medium", "Low"], index=1)
            det_owner = st.text_input("Assigned Owner *", value="incident-response@executionops.demo")

        det_desc = st.text_area("Problem Description *", value=prefill_desc, height=110, placeholder="Describe the incident symptoms, timeline, logs, and impact…")

        st.markdown("#### 2. Operational Metrics (Optional measurements — leave blank if unmeasured)")
        st.caption("ExecutionOps does NOT fabricate numbers. Missing measurements are explicitly disclosed and weights redistributed.")

        m_col1, m_col2 = st.columns(2)
        with m_col1:
            include_error_rate = st.checkbox("Include Error Rate measurement", value=False)
            val_error_rate = st.number_input("Error Rate (%)", 0.0, 100.0, 5.0, step=0.5) if include_error_rate else None

            include_latency = st.checkbox("Include Average Latency measurement", value=False)
            val_latency = st.number_input("Observed Latency (ms)", 0.0, 60000.0, 850.0, step=25.0) if include_latency else None
            baseline_latency = st.number_input("Expected Baseline Latency (ms)", 10.0, 10000.0, 200.0, step=25.0)

        with m_col2:
            include_users = st.checkbox("Include Affected User Count", value=False)
            val_users = st.number_input("Affected Users", 0, 10_000_000, 1200, step=100) if include_users else None

            include_impact = st.checkbox("Include Estimated Financial Impact", value=False)
            val_impact = st.number_input("Estimated Impact (USD)", 0.0, 50_000_000.0, 15000.0, step=1000.0) if include_impact else None

        st.markdown("#### 3. Log Excerpts & Technical Notes")
        det_logs = st.text_area("Log Snippet / Stack Trace (optional):", height=80, placeholder="e.g. 504 Gateway Timeout or connection pool exhausted...")

        submitted = st.form_submit_button("🚀 Analyze Risk & Save Incident", type="primary")

    if submitted:
        errors = []
        if not det_title.strip():
            errors.append("Title is required.")
        if not det_app.strip():
            errors.append("Application is required.")
        if not det_desc.strip():
            errors.append("Description is required.")

        if errors:
            for err in errors:
                st.error(err)
        else:
            with st.spinner("Calculating dynamic risk score and analyzing root cause…"):
                score_res = calculate_risk_score(
                    severity=det_sev,
                    error_rate=val_error_rate,
                    avg_latency_ms=val_latency,
                    affected_users=val_users,
                    business_impact=val_impact,
                    baseline_latency_ms=baseline_latency,
                )

                inc_id = f"INC-{uuid.uuid4().hex[:8].upper()}"

                inc_record = {
                    "incident_id": inc_id,
                    "title": det_title.strip(),
                    "description": det_desc.strip(),
                    "application": det_app.strip(),
                    "environment": det_env,
                    "severity": det_sev,
                    "status": "Open",
                    "error_rate": val_error_rate if val_error_rate is not None else 0.0,
                    "avg_latency_ms": val_latency if val_latency is not None else 0.0,
                    "affected_users": int(val_users) if val_users is not None else 0,
                    "business_impact": val_impact if val_impact is not None else 0.0,
                    "root_cause": "",
                    "recommended_remediation": "",
                    "assigned_owner": det_owner.strip(),
                    "resolution_notes": f"Logs: {det_logs}" if det_logs.strip() else "",
                    "risk_score": score_res.total_score,
                    "risk_level": score_res.risk_level,
                    "is_demo": 0,
                    "created_at": datetime.utcnow().isoformat(),
                    "updated_at": datetime.utcnow().isoformat(),
                }

                # Root-cause analysis
                rca = analyze_root_cause(inc_record)
                inc_record["root_cause"] = rca.suspected_cause

                # Recommendations
                recs = generate_recommendations(inc_record, rca.suspected_cause)
                if recs:
                    inc_record["recommended_remediation"] = recs[0].action

                # Save incident
                insert_incident(inc_record)

                # Save recommendations
                for r in recs:
                    insert_recommendation(r.to_dict())

                # Audit event
                evt = AuditEvent(
                    incident_id=inc_id,
                    event_type="creation",
                    actor=det_owner.strip(),
                    description=f"Incident created via Detailed Analysis: {det_title.strip()}",
                )
                insert_audit_event(evt.to_dict())

                # Clear prefill
                st.session_state.pop("detailed_desc_prefill", None)

            st.success(f"✅ Incident **{inc_id}** created and saved to SQLite!")

            # Display Analysis Summary
            st.divider()
            st.markdown("### 📊 Dynamic Analysis Summary")

            s_col1, s_col2, s_col3 = st.columns(3)
            s_col1.metric("Risk Score", f"{score_res.total_score:.1f} / 100", score_res.risk_level)
            s_col2.metric("Provisional Status", "Provisional (Missing Metrics)" if score_res.is_provisional else "Complete")
            s_col3.metric("Suspected Cause", rca.suspected_cause[:35] + "...")

            st.info(f"**Factor Breakdown:** {score_res.explanation}")

            if score_res.is_provisional:
                st.warning(f"⚠️ **Missing Factors Disclosed:** {', '.join(score_res.missing_factors)}. Available weights were normalized so total active weight = 100%.")

            # Root Cause Evidence
            st.markdown("#### 🔬 Root Cause Findings")
            st.write(f"**Hypothesis:** {rca.suspected_cause}")
            st.write(f"**Confidence:** {rca.confidence_label} ({rca.confidence*100:.0f}%)")
            for sig in rca.signals:
                st.markdown(f"- {sig}")

            # Generated Recommendations
            st.markdown("#### 🛠 Generated Remediation Plan")
            for r in recs:
                st.markdown(f"- **{r.action}** [{r.risk_level} Risk] — Approval: {'Required' if r.requires_approval else 'None'}")


# ===========================================================================
# PAGE 3: Executive Overview
# ===========================================================================

elif page == "📊 Executive Overview":
    st.title("📊 Executive Overview")
    st.caption("Real-time operational intelligence · Direct SQLite database telemetry")

    # Source Filter: All / User Created / Simulated Demo
    src_filter = st.radio(
        "Incident Data Source Filter:",
        ["All Incidents", "User Created Only", "Simulated Demo Only"],
        horizontal=True,
        key="exec_source_filter",
    )

    demo_param = None
    if src_filter == "User Created Only":
        demo_param = 0
    elif src_filter == "Simulated Demo Only":
        demo_param = 1

    incidents = search_incidents(is_demo=demo_param)
    status_counts = get_incident_counts_by_status()
    severity_counts = get_incident_counts_by_severity()
    mttr = compute_mean_time_to_resolution()

    total = len(incidents)

    if total == 0:
        st.info("ℹ️ No incidents match the selected filter. You can triage a problem using Quick Explanation, submit one via Detailed Analysis, or load simulated demo incidents using the sidebar.")
        if st.button("Load Simulated Demo Incidents", key="exec_load_demo"):
            load_sample_data()
            st.rerun()
    else:
        open_count = sum(1 for i in incidents if i["status"] == "Open")
        investigating = sum(1 for i in incidents if i["status"] == "Investigating")
        awaiting = sum(1 for i in incidents if i["status"] == "Awaiting Approval")
        resolved = sum(1 for i in incidents if i["status"] in ("Resolved", "Closed"))
        critical_open = sum(1 for i in incidents if i["severity"] == "Critical" and i["status"] not in ("Resolved", "Closed"))

        # KPI row
        col1, col2, col3, col4, col5, col6 = st.columns(6)
        with col1:
            st.metric("Total Incidents", total)
        with col2:
            st.metric("🔴 Active Incidents", open_count + investigating)
        with col3:
            st.metric("⚡ Critical Active", critical_open)
        with col4:
            st.metric("⏳ Awaiting Approval", awaiting)
        with col5:
            st.metric("✅ Resolved/Closed", resolved)
        with col6:
            mttr_label = f"{mttr:.1f}h" if mttr else "N/A"
            st.metric("⏱ MTTR", mttr_label)

        st.divider()

        col_l, col_r = st.columns(2)

        with col_l:
            # Severity distribution
            sev_dist = {}
            for inc in incidents:
                s = inc["severity"]
                sev_dist[s] = sev_dist.get(s, 0) + 1

            if sev_dist:
                fig_sev = px.pie(
                    values=list(sev_dist.values()),
                    names=list(sev_dist.keys()),
                    title="Incident Severity Distribution",
                    color=list(sev_dist.keys()),
                    color_discrete_map=SEVERITY_COLORS,
                    hole=0.45,
                )
                fig_sev.update_layout(
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                    font_color="#e8ecf4",
                    legend=dict(font=dict(color="#e8ecf4")),
                )
                st.plotly_chart(fig_sev, use_container_width=True)

        with col_r:
            # Status distribution
            stat_dist = {}
            for inc in incidents:
                st_val = inc["status"]
                stat_dist[st_val] = stat_dist.get(st_val, 0) + 1

            if stat_dist:
                fig_stat = px.bar(
                    x=list(stat_dist.keys()),
                    y=list(stat_dist.values()),
                    title="Incidents by Status",
                    color=list(stat_dist.keys()),
                    color_discrete_map=STATUS_COLORS,
                )
                fig_stat.update_layout(
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                    font_color="#e8ecf4",
                    showlegend=False,
                    xaxis=dict(gridcolor="#2d3546"),
                    yaxis=dict(gridcolor="#2d3546"),
                )
                st.plotly_chart(fig_stat, use_container_width=True)

        # Incident trend
        df_all = pd.DataFrame(incidents)
        df_all["date"] = pd.to_datetime(df_all["created_at"]).dt.date
        df_trend = df_all.groupby("date").size().reset_index(name="count")
        fig_trend = px.area(
            df_trend, x="date", y="count",
            title="Incident Volume Over Time",
            color_discrete_sequence=["#6366f1"],
        )
        fig_trend.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#e8ecf4",
            xaxis=dict(gridcolor="#2d3546"),
            yaxis=dict(gridcolor="#2d3546"),
        )
        st.plotly_chart(fig_trend, use_container_width=True)

        # Risk score distribution
        fig_risk = px.histogram(
            df_all, x="risk_score", nbins=20,
            title="Risk Score Distribution",
            color_discrete_sequence=["#f59e0b"],
            labels={"risk_score": "Risk Score (0–100)"},
        )
        fig_risk.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#e8ecf4",
            xaxis=dict(gridcolor="#2d3546"),
            yaxis=dict(gridcolor="#2d3546"),
        )
        st.plotly_chart(fig_risk, use_container_width=True)

        # Recent critical incidents table
        st.markdown('<div class="section-header"><h3>Active High & Critical Incidents</h3></div>', unsafe_allow_html=True)
        critical = [i for i in incidents if i["severity"] in ("Critical", "High")][:8]
        if critical:
            df_crit = pd.DataFrame(critical)[["incident_id", "title", "application", "severity", "status", "risk_score", "affected_users", "is_demo"]]
            df_crit["is_demo"] = df_crit["is_demo"].map({1: "Simulated Demo", 0: "User Created"})
            df_crit.columns = ["ID", "Title", "Application", "Severity", "Status", "Risk Score", "Affected Users", "Record Type"]
            st.dataframe(df_crit, use_container_width=True, hide_index=True)


# ===========================================================================
# PAGE 4: Incident Explorer
# ===========================================================================

elif page == "🔍 Incident Explorer":
    st.title("🔍 Incident Explorer")
    st.caption("Search, filter, and inspect incidents persisted in SQLite")

    with st.expander("🔎 Filter Incidents", expanded=True):
        fc1, fc2, fc3, fc4, fc5 = st.columns(5)
        with fc1:
            f_src = st.selectbox("Record Type", ["All", "User Created", "Simulated Demo"], key="exp_src")
        with fc2:
            f_sev = st.selectbox("Severity", ["All", "Critical", "High", "Medium", "Low"], key="explorer_sev")
        with fc3:
            statuses = ["All"] + [s.value for s in IncidentStatus]
            f_status = st.selectbox("Status", statuses, key="explorer_status")
        with fc4:
            f_env = st.selectbox("Environment", ["All", "Production", "Staging", "Development"], key="explorer_env")
        with fc5:
            apps = ["All"] + get_distinct_applications()
            f_app = st.selectbox("Application", apps, key="explorer_app")

        f_kw = st.text_input("🔍 Keyword search (title, description, application)", key="explorer_kw")

    demo_val = None
    if f_src == "User Created":
        demo_val = 0
    elif f_src == "Simulated Demo":
        demo_val = 1

    incidents = search_incidents(
        severity=f_sev if f_sev != "All" else None,
        status=f_status if f_status != "All" else None,
        environment=f_env if f_env != "All" else None,
        application=f_app if f_app != "All" else None,
        keyword=f_kw or None,
        is_demo=demo_val,
    )

    st.markdown(f"**{len(incidents)} incidents found**")

    if not incidents:
        st.info("No incidents match the current filters.")
    else:
        df = pd.DataFrame(incidents)
        display_cols = ["incident_id", "title", "application", "environment", "severity", "status", "risk_score", "risk_level", "affected_users", "is_demo", "created_at"]
        df_display = df[display_cols].copy()
        df_display["is_demo"] = df_display["is_demo"].map({1: "Demo", 0: "User"})
        df_display.columns = ["ID", "Title", "App", "Env", "Severity", "Status", "Risk Score", "Risk Level", "Affected Users", "Source", "Created"]
        df_display["Created"] = pd.to_datetime(df_display["Created"]).dt.strftime("%Y-%m-%d %H:%M")

        # Row selection
        selected_id = st.selectbox(
            "Select an incident to view immediate details:",
            options=["— Select —"] + [i["incident_id"] for i in incidents],
            format_func=lambda x: x if x == "— Select —" else f"{x} — {next((i['title'] for i in incidents if i['incident_id']==x), x)}",
            key="explorer_select",
        )

        st.dataframe(df_display, use_container_width=True, hide_index=True)

        if selected_id and selected_id != "— Select —":
            inc = get_incident_by_id(selected_id)
            if inc:
                st.divider()
                st.subheader(f"📋 {inc['title']}")
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Severity", inc["severity"])
                m2.metric("Risk Score", f"{inc['risk_score']:.1f} / 100")
                m3.metric("Affected Users", f"{inc['affected_users']:,}")
                m4.metric("Business Impact", f"${inc['business_impact']:,.0f}")

                # RCA
                st.markdown("#### 🔬 Root-Cause Analysis")
                rca = analyze_root_cause(inc)
                st.info(f"**Suspected Cause:** {rca.suspected_cause}")
                st.write(f"**Confidence:** {rca.confidence_label} ({rca.confidence*100:.0f}%)")
                for sig in rca.signals:
                    st.markdown(f"- {sig}")
                st.caption(rca.disclaimer)

                # Risk breakdown
                st.markdown("#### 📊 Risk Score Breakdown")
                result = score_incident(inc)
                st.write(f"**Formula Explanation:** {result.explanation}")


# ===========================================================================
# PAGE 5: Incident Details
# ===========================================================================

elif page == "📋 Incident Details":
    st.title("📋 Incident Details")

    incidents = get_all_incidents()
    if not incidents:
        st.info("No incidents found. Triage a problem or load demo data.")
    else:
        incident_ids = [i["incident_id"] for i in incidents]
        selected_id = st.selectbox(
            "Select Incident",
            incident_ids,
            format_func=lambda x: f"{x} — {next((i['title'] for i in incidents if i['incident_id'] == x), x)}",
            key="details_select",
        )

        inc = get_incident_by_id(selected_id)
        if inc:
            # Header info
            badge_type = source_badge(inc.get("is_demo", 0))
            st.markdown(f"### {inc['title']} &nbsp; {badge_type}", unsafe_allow_html=True)
            st.caption(f"Incident ID: `{inc['incident_id']}` · Created: {inc['created_at'][:19]} · Updated: {inc['updated_at'][:19]}")

            tab1, tab2, tab3, tab4, tab5 = st.tabs([
                "📊 Overview & Metrics",
                "🔬 Root Cause",
                "🛠 Recommendations",
                "📝 Status & Lifecycle",
                "🤖 AI Analysis",
            ])

            with tab1:
                col1, col2, col3, col4 = st.columns(4)
                col1.metric("Severity", inc["severity"])
                col2.metric("Status", inc["status"])
                col3.metric("Risk Score", f"{inc['risk_score']:.1f} / 100", inc["risk_level"])
                col4.metric("Environment", inc["environment"])

                st.markdown("#### Description")
                st.write(inc["description"])

                st.markdown("#### Operational Measurements")
                om1, om2, om3, om4 = st.columns(4)
                om1.metric("Error Rate", f"{inc['error_rate']:.1f}%")
                om2.metric("Avg Latency", f"{inc['avg_latency_ms']:.0f} ms")
                om3.metric("Affected Users", f"{inc['affected_users']:,}")
                om4.metric("Business Impact", f"${inc['business_impact']:,.0f}")

                # Risk breakdown
                st.markdown("#### Risk Score Decomposition")
                result = score_incident(inc)
                st.info(result.explanation)

            with tab2:
                rca = analyze_root_cause(inc)
                st.markdown("#### Suspected Root Cause")
                st.info(f"**{rca.suspected_cause}**")
                st.markdown(f"**Confidence:** {rca.confidence_label} ({rca.confidence*100:.0f}%)")

                st.markdown("#### Detected Evidence Signals")
                for sig in rca.signals:
                    st.markdown(f"- {sig}")

                if rca.contradictory_evidence:
                    st.markdown("#### Normal / Contradictory Evidence")
                    for c in rca.contradictory_evidence:
                        st.markdown(f"- {c}")

                if rca.missing_evidence:
                    st.markdown("#### Missing Information for Full Diagnosis")
                    for m in rca.missing_evidence:
                        st.markdown(f"- ❓ {m}")

                st.caption(rca.disclaimer)

            with tab3:
                st.markdown("#### Remediation Plan")
                recs = get_recommendations_for_incident(inc["incident_id"])
                if not recs:
                    st.info("No recommendations found for this incident.")
                for rec in recs:
                    risk_color = {"High": "🔴", "Medium": "🟡", "Low": "🟢"}.get(rec["risk_level"], "⚪")
                    approval_note = "🔒 Requires approval" if rec["requires_approval"] else "✅ No approval required"
                    with st.expander(f"{risk_color} {rec['action']} [{rec['risk_level']} Risk] — Status: {rec['status']} — {approval_note}"):
                        st.markdown(f"**Reason:** {rec['reason']}")
                        st.markdown(f"**Expected Benefit:** {rec['expected_benefit']}")
                        st.markdown("**Verification Checklist:**")
                        for step in rec["verification_steps"].split("|"):
                            if step.strip():
                                st.markdown(f"  - {step.strip()}")
                        st.caption(f"Recommendation ID: {rec['rec_id']}")

            with tab4:
                st.markdown("#### 📝 Update Lifecycle Status")
                current_status = IncidentStatus(inc["status"]) if inc["status"] in [s.value for s in IncidentStatus] else None
                valid_next = VALID_TRANSITIONS.get(current_status, []) if current_status else []

                if valid_next:
                    with st.form(f"status_form_{inc['incident_id']}"):
                        new_status = st.selectbox("New Status", [s.value for s in valid_next])
                        changed_by = st.text_input("Decision Maker / Team", value="ops-engineer")
                        notes = st.text_area("Status Change Notes (optional)")
                        submitted = st.form_submit_button("Update Status", type="primary")

                        if submitted:
                            history = StatusHistory(
                                incident_id=inc["incident_id"],
                                from_status=inc["status"],
                                to_status=new_status,
                                changed_by=changed_by,
                                notes=notes,
                            )
                            insert_status_history(history.to_dict())
                            update_incident(inc["incident_id"], {"status": new_status})

                            event = AuditEvent(
                                incident_id=inc["incident_id"],
                                event_type="status_change",
                                actor=changed_by,
                                description=f"Status changed from '{inc['status']}' to '{new_status}'. Notes: {notes or 'None'}",
                            )
                            insert_audit_event(event.to_dict())
                            st.success(f"Status updated to **{new_status}**.")
                            st.rerun()
                else:
                    st.info(f"Incident is in terminal status: **{inc['status']}**.")

                st.markdown("#### 🕐 Status History")
                history = get_status_history(inc["incident_id"])
                if history:
                    df_h = pd.DataFrame(history)[["changed_at", "from_status", "to_status", "changed_by", "notes"]]
                    df_h.columns = ["Timestamp", "From", "To", "Changed By", "Notes"]
                    st.dataframe(df_h, use_container_width=True, hide_index=True)

            with tab5:
                st.markdown("#### 🤖 AI-Powered Analysis")
                provider = get_provider_name()
                st.caption(f"Provider: **{provider}**")

                if not is_llm_available():
                    st.info("No external LLM API key configured. The application automatically generates an intelligent rule-based summary without external dependencies.")

                if st.button("Generate AI Explanation", key=f"llm_{inc['incident_id']}", type="primary"):
                    with st.spinner("Generating structured explanation…"):
                        result_llm = get_llm_explanation(inc)
                    if result_llm["error"]:
                        st.warning(f"Note: {result_llm['error']}")
                    if result_llm["fallback"]:
                        st.info("Displaying deterministic rule-based analysis (fallback mode).")
                    st.markdown(result_llm["text"])


# ===========================================================================
# PAGE 6: Remediation Center
# ===========================================================================

elif page == "🛠 Remediation Center":
    st.title("🛠 Remediation Center")
    st.caption("Human-in-the-loop approval workflow for sensitive operational remediation")

    tabs = st.tabs(["⏳ Pending Approvals", "📋 All Recommendations", "✅ Decision History"])

    with tabs[0]:
        st.subheader("Pending Approvals")
        pending = get_pending_recommendations()
        if not pending:
            st.success("No pending recommendations. All remediation actions are up to date! ✅")
        else:
            for rec in pending:
                risk_color = {"High": "🔴", "Medium": "🟡", "Low": "🟢"}.get(rec["risk_level"], "⚪")
                with st.expander(
                    f"{risk_color} [{rec['risk_level']} Risk] {rec['action']} — Incident: {rec.get('incident_title', rec['incident_id'])}",
                    expanded=True,
                ):
                    st.markdown(f"**Reason:** {rec['reason']}")
                    st.markdown(f"**Expected Benefit:** {rec['expected_benefit']}")
                    st.markdown("**Verification Steps Checklist:**")
                    for step in rec["verification_steps"].split("|"):
                        if step.strip():
                            st.markdown(f"  - {step.strip()}")

                    # Decision Form
                    with st.form(f"approval_form_{rec['rec_id']}"):
                        st.markdown("##### Record Decision")
                        dec_col1, dec_col2 = st.columns(2)
                        with dec_col1:
                            decision = st.selectbox(
                                "Decision",
                                ["Approve", "Reject", "Request Changes"],
                                key=f"dec_{rec['rec_id']}",
                            )
                            dec_maker = st.text_input(
                                "Decision Maker (Name / Role) *",
                                value="lead-sre",
                                key=f"maker_{rec['rec_id']}",
                            )
                        with dec_col2:
                            comments = st.text_area(
                                "Comments (Required if Rejecting) *",
                                placeholder="Explain rationale for this decision…",
                                key=f"comm_{rec['rec_id']}",
                            )

                        dec_submitted = st.form_submit_button("Submit Decision", type="primary")

                        if dec_submitted:
                            if decision == "Reject" and not comments.strip():
                                st.error("A comment is strictly required when rejecting a recommendation.")
                            elif not dec_maker.strip():
                                st.error("Decision maker identity is required.")
                            else:
                                new_rec_status = {
                                    "Approve": "Approved",
                                    "Reject": "Rejected",
                                    "Request Changes": "Changes Requested",
                                }[decision]

                                update_recommendation_status(rec["rec_id"], new_rec_status)

                                app_rec = ApprovalRecord(
                                    rec_id=rec["rec_id"],
                                    incident_id=rec["incident_id"],
                                    decision=decision,
                                    decision_maker=dec_maker.strip(),
                                    comments=comments.strip(),
                                )
                                insert_approval(app_rec.to_dict())

                                evt = AuditEvent(
                                    incident_id=rec["incident_id"],
                                    event_type="approval_decision",
                                    actor=dec_maker.strip(),
                                    description=f"Recommendation '{rec['action']}' marked as '{new_rec_status}'. Comment: {comments.strip() or 'None'}",
                                )
                                insert_audit_event(evt.to_dict())

                                st.success(f"Decision recorded: **{new_rec_status}**.")
                                st.rerun()

    with tabs[1]:
        st.subheader("All Recommendations")
        incidents = get_all_incidents()
        all_recs = []
        for inc in incidents:
            recs = get_recommendations_for_incident(inc["incident_id"])
            for r in recs:
                r["incident_title"] = inc["title"]
            all_recs.extend(recs)

        if all_recs:
            df_recs = pd.DataFrame(all_recs)[["rec_id", "incident_id", "incident_title", "action", "risk_level", "requires_approval", "status", "created_at"]]
            df_recs.columns = ["Rec ID", "Incident ID", "Title", "Action", "Risk Level", "Approval Required", "Status", "Created"]
            df_recs["Approval Required"] = df_recs["Approval Required"].map({1: "Yes", 0: "No", True: "Yes", False: "No"})
            st.dataframe(df_recs, use_container_width=True, hide_index=True)
        else:
            st.info("No recommendations found.")

    with tabs[2]:
        st.subheader("Decision History")
        approvals = get_all_approvals()
        if approvals:
            df_apr = pd.DataFrame(approvals)[["approval_id", "rec_id", "incident_id", "decision", "decision_maker", "comments", "decided_at"]]
            df_apr.columns = ["Approval ID", "Rec ID", "Incident ID", "Decision", "Decision Maker", "Comments", "Decided At"]
            st.dataframe(df_apr, use_container_width=True, hide_index=True)
        else:
            st.info("No decisions recorded yet.")


# ===========================================================================
# PAGE 7: Audit & Analytics
# ===========================================================================

elif page == "📈 Audit & Analytics":
    st.title("📈 Audit & Analytics")

    tabs = st.tabs(["📋 Audit Trail", "📊 Performance Analytics", "💾 Export Data"])

    with tabs[0]:
        st.subheader("Audit Event Log")
        events = get_all_audit_events(limit=500)
        if events:
            df_evt = pd.DataFrame(events)
            df_evt["occurred_at"] = pd.to_datetime(df_evt["occurred_at"])
            df_evt = df_evt.sort_values("occurred_at", ascending=False)

            event_types = ["All"] + sorted(df_evt["event_type"].unique().tolist())
            selected_type = st.selectbox("Filter by event type:", event_types, key="audit_type_filter")
            if selected_type != "All":
                df_evt = df_evt[df_evt["event_type"] == selected_type]

            st.dataframe(
                df_evt[["occurred_at", "event_id", "incident_id", "event_type", "actor", "description"]].rename(columns={
                    "occurred_at": "Timestamp", "event_id": "Event ID",
                    "incident_id": "Incident ID", "event_type": "Type",
                    "actor": "Actor", "description": "Description"
                }),
                use_container_width=True, hide_index=True
            )

            df_evt["date"] = df_evt["occurred_at"].dt.date
            timeline = df_evt.groupby(["date", "event_type"]).size().reset_index(name="count")
            fig_tl = px.bar(timeline, x="date", y="count", color="event_type",
                            title="Audit Event Timeline",
                            color_discrete_sequence=px.colors.qualitative.Set2)
            fig_tl.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                                  font_color="#e8ecf4", xaxis=dict(gridcolor="#2d3546"),
                                  yaxis=dict(gridcolor="#2d3546"))
            st.plotly_chart(fig_tl, use_container_width=True)
        else:
            st.info("No audit events recorded yet.")

    with tabs[1]:
        st.subheader("Operational Analytics")
        approvals = get_all_approvals()
        incidents = get_all_incidents()

        if approvals:
            df_apr = pd.DataFrame(approvals)
            decision_counts = df_apr["decision"].value_counts().to_dict()
            col1, col2, col3 = st.columns(3)
            col1.metric("Total Decisions", len(approvals))
            col2.metric("✅ Approved", decision_counts.get("Approved", 0))
            col3.metric("❌ Rejected", decision_counts.get("Rejected", 0))

            fig_dec = px.pie(
                values=list(decision_counts.values()),
                names=list(decision_counts.keys()),
                title="Approval Decision Distribution",
                color_discrete_sequence=px.colors.qualitative.Safe,
                hole=0.4,
            )
            fig_dec.update_layout(paper_bgcolor="rgba(0,0,0,0)", font_color="#e8ecf4")
            st.plotly_chart(fig_dec, use_container_width=True)

        if incidents:
            df_inc = pd.DataFrame(incidents)
            df_app_risk = df_inc.groupby("application")["risk_score"].mean().reset_index()
            df_app_risk.columns = ["Application", "Avg Risk Score"]
            df_app_risk = df_app_risk.sort_values("Avg Risk Score", ascending=False)
            fig_app = px.bar(df_app_risk, x="Application", y="Avg Risk Score",
                              title="Average Risk Score by Application",
                              color="Avg Risk Score", color_continuous_scale="RdYlGn_r")
            fig_app.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                                   font_color="#e8ecf4", xaxis=dict(gridcolor="#2d3546"),
                                   yaxis=dict(gridcolor="#2d3546"), xaxis_tickangle=-30)
            st.plotly_chart(fig_app, use_container_width=True)

    with tabs[2]:
        st.subheader("Export System Data")
        incidents = get_all_incidents()
        events = get_all_audit_events(limit=1000)
        approvals = get_all_approvals()

        col_e1, col_e2, col_e3 = st.columns(3)
        with col_e1:
            if incidents:
                df_export = pd.DataFrame(incidents)
                st.download_button(
                    "📥 Download Incidents (CSV)",
                    data=df_export.to_csv(index=False),
                    file_name=f"executionops_incidents_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv",
                    mime="text/csv",
                )
        with col_e2:
            if events:
                df_evt_export = pd.DataFrame(events)
                st.download_button(
                    "📥 Download Audit Events (CSV)",
                    data=df_evt_export.to_csv(index=False),
                    file_name=f"executionops_audit_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv",
                    mime="text/csv",
                )
        with col_e3:
            if approvals:
                df_apr_export = pd.DataFrame(approvals)
                st.download_button(
                    "📥 Download Approvals (CSV)",
                    data=df_apr_export.to_csv(index=False),
                    file_name=f"executionops_approvals_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv",
                    mime="text/csv",
                )


# ===========================================================================
# PAGE 8: Anomaly Detection
# ===========================================================================

elif page == "🤖 Anomaly Detection":
    st.title("🤖 Anomaly Detection")
    st.caption(
        "⚠️ **All data below is synthetic and generated for demonstration purposes only. "
        "This does not represent real production telemetry.**"
    )

    from src.anomaly_detection import run_all_anomaly_detection, METRIC_LABELS, METRIC_UNITS

    with st.spinner("Running anomaly detection on synthetic time-series data…"):
        reports = run_all_anomaly_detection()

    metric_names = list(reports.keys())
    selected_metric = st.selectbox(
        "Select metric to analyze:",
        metric_names,
        format_func=lambda x: METRIC_LABELS.get(x, x),
        key="anomaly_metric",
    )

    report = reports[selected_metric]
    unit = METRIC_UNITS.get(selected_metric, "")
    label = METRIC_LABELS.get(selected_metric, selected_metric)

    col1, col2, col3 = st.columns(3)
    col1.metric("Method", "Z-Score (±2.5σ)")
    col2.metric("Data Points", len(report.df))
    col3.metric("Anomalies Detected", len(report.anomalies))

    df_plot = report.df.copy()
    df_plot["timestamp"] = pd.to_datetime(df_plot["timestamp"])
    normal = df_plot[~df_plot["is_anomaly"]]
    anomalous = df_plot[df_plot["is_anomaly"]]

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=normal["timestamp"], y=normal["value"],
        mode="lines", name="Normal",
        line=dict(color="#6366f1", width=1.5),
    ))
    fig.add_trace(go.Scatter(
        x=anomalous["timestamp"], y=anomalous["value"],
        mode="markers", name="Anomaly",
        marker=dict(color="#dc2626", size=8, symbol="x"),
    ))
    fig.update_layout(
        title=f"{label} — Anomaly Detection (Synthetic Data)",
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font_color="#e8ecf4",
        xaxis=dict(gridcolor="#2d3546"),
        yaxis=dict(gridcolor="#2d3546", title=f"{label} ({unit.strip()})"),
        legend=dict(font=dict(color="#e8ecf4")),
    )
    st.plotly_chart(fig, use_container_width=True)

    if report.anomalies:
        st.subheader("Flagged Outliers")
        rows = []
        for a in report.anomalies:
            rows.append({
                "Timestamp": a.timestamp,
                "Value": f"{a.value}{unit}",
                "Mean": f"{a.mean}{unit}",
                "Std Dev": f"{a.std}{unit}",
                "Z-Score": f"{a.z_score:.2f}",
                "Reason": a.reason,
            })
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


# ===========================================================================
# PAGE 9: System Information
# ===========================================================================

elif page == "ℹ️ System Information":
    st.title("ℹ️ System Information")

    col1, col2 = st.columns(2)

    with col1:
        st.subheader("Application")
        st.markdown(f"""
        | Property | Value |
        |---|---|
        | **Name** | ExecutionOps — Incident Intelligence Platform |
        | **Version** | {__version__} |
        | **Primary Modes** | Mode A (Quick Triage) & Mode B (Detailed Analysis) |
        | **Framework** | Streamlit |
        | **Python** | {sys.version.split()[0]} |
        """)

        st.subheader("Database Status")
        db_path = DEFAULT_DB_PATH
        db_exists = db_path.exists()
        db_size = f"{db_path.stat().st_size / 1024:.1f} KB" if db_exists else "N/A"
        incidents = get_all_incidents()
        events = get_all_audit_events(limit=9999)

        st.markdown(f"""
        | Property | Value |
        |---|---|
        | **Type** | SQLite (WAL mode, Foreign Keys ON) |
        | **Path** | `{db_path}` |
        | **Status** | {'✅ Connected' if db_exists else '❌ Not found'} |
        | **Size** | {db_size} |
        | **Total Incidents** | {len(incidents)} |
        | **Audit Events** | {len(events)} |
        """)

    with col2:
        st.subheader("Intelligence Architecture")
        from src.root_cause import get_all_rule_names
        rule_names = get_all_rule_names()
        st.markdown(f"""
        | Component | Type | Status |
        |---|---|---|
        | Natural Language Engine | Layered NLU (Phrases, Pairs, Negation) | ✅ Active (8 categories) |
        | Risk Scoring | Weighted formula with missing metric disclosure | ✅ Active |
        | Root-Cause Analysis | Rule-based engine with evidence extraction | ✅ Active ({len(rule_names)} rules) |
        | Recommendation Engine | Action mapping with verification steps | ✅ Active |
        | Anomaly Detection | Z-Score statistical (synthetic baseline) | ✅ Active |
        | LLM Integration | Optional API with rule fallback | {'✅ Configured' if is_llm_available() else '⚠️ Fallback active'} |
        """)

        st.markdown("**Active Categories in NLU Lexicon:**")
        for cat in CATEGORIES.values():
            st.markdown(f"  - `{cat}`")

    st.divider()
    st.subheader("⚠️ Prototype Security Limitations")
    st.markdown("""
    | Limitation | Notes |
    |---|---|
    | **Identity & Auth** | Decision maker and actor fields are plain text — not production authentication |
    | **Simulated Data** | Sample incidents and anomaly detection use generated data |
    | **Rule-based RCA** | Diagnoses represent heuristic hypotheses, not guaranteed causal proof |
    | **No Real Execution** | Infrastructure commands are never executed directly; all remediation is advisory |
    | **Single-user** | Not architected for multi-user concurrent writes or enterprise RBAC |
    """)

    st.divider()
    st.markdown("""
    <div class="disclaimer">
    <strong>Disclaimer:</strong> ExecutionOps is an independently developed portfolio project
    created by Aadithya Sreekaant P. It is not an official Myridius product and is not affiliated
    with or endorsed by Myridius or any of its clients. All data, incidents, metrics, and
    analysis results are simulated for demonstration purposes only.
    </div>
    """, unsafe_allow_html=True)
