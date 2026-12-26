"""Controlled Human-in-the-Loop remediation lifecycle UI with RBAC enforcement."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.auth import AuthenticatedUser
from src.database import (
    DEFAULT_DB_PATH,
    get_all_approvals,
    get_pending_recommendations,
)
from src.remediation_workflow import (
    LIFECYCLE_STAGES,
    decide_recommendation,
    get_executions_for_incident,
    simulate_remediation_action,
    verify_remediation,
)


def render_hitl_remediation_view(user: AuthenticatedUser) -> None:
    st.title("🛡️ Controlled Remediation Workflow (HITL)")
    st.markdown(
        '<div class="sim-banner">Lifecycle: ' + " → ".join(LIFECYCLE_STAGES) +
        " · Simulation-only (no destructive infrastructure commands ever run).</div>",
        unsafe_allow_html=True,
    )

    can_approve = user.has_permission("recommendations:approve")
    if not can_approve:
        st.warning(
            f"Signed in as `{user.role}` (read/operate only). Sign in as `approver` in the sidebar "
            "to approve/reject recommendations, simulate dry-run actions, or trigger rollback simulations."
        )

    pending = get_pending_recommendations(DEFAULT_DB_PATH)
    st.subheader(f"Pending Recommendations ({len(pending)})")
    if not pending:
        st.info("No pending recommendations awaiting approval.")
    else:
        for rec in pending[:10]:
            with st.expander(f"{rec['rec_id']} · {rec['incident_title']} ({rec['severity']})", expanded=False):
                st.write(f"**Action:** {rec['action']}")
                st.write(f"**Reason:** {rec['reason']}")
                st.write(f"**Risk Level:** `{rec['risk_level']}` | **Incident:** `{rec['incident_id']}`")
                comments = st.text_input("Decision comments", key=f"c_{rec['rec_id']}")
                c1, c2, c3 = st.columns(3)
                if c1.button("Approve", key=f"app_{rec['rec_id']}", disabled=not can_approve, type="primary"):
                    decide_recommendation(rec["rec_id"], rec["incident_id"], "Approved", user.username, user.role, comments, DEFAULT_DB_PATH)
                    st.success(f"Approved {rec['rec_id']}.")
                    st.rerun()
                if c2.button("Reject", key=f"rej_{rec['rec_id']}", disabled=not can_approve):
                    decide_recommendation(rec["rec_id"], rec["incident_id"], "Rejected", user.username, user.role, comments, DEFAULT_DB_PATH)
                    st.warning(f"Rejected {rec['rec_id']}.")
                    st.rerun()
                if c3.button("Simulate Action (after approve)", key=f"sim_p_{rec['rec_id']}", disabled=True):
                    pass

    approvals = get_all_approvals(DEFAULT_DB_PATH)
    approved_recs = [a for a in approvals if a.get("decision") == "Approved"]
    st.subheader(f"Approval History ({len(approvals)})")
    if approvals:
        st.dataframe(pd.DataFrame(approvals), use_container_width=True, hide_index=True)

    st.subheader("Simulate & Verify Approved Actions")
    if approved_recs and can_approve:
        chosen = st.selectbox(
            "Select Approved Recommendation",
            approved_recs,
            format_func=lambda a: f"{a['rec_id']} ({a['incident_id']}) — approved by {a['decision_maker']}",
        )
        action_label = st.text_input("Action label (dry-run simulation)", value="Apply configuration rollback (dry-run)")
        if st.button("Run Dry-Run Simulation", type="primary"):
            out = simulate_remediation_action(
                chosen["rec_id"], chosen["incident_id"], user.username, user.role, action_label, DEFAULT_DB_PATH
            )
            st.success(out["outcome"])
            st.rerun()

    executions = get_executions_for_incident(db_path=DEFAULT_DB_PATH)
    if executions:
        st.subheader("Simulated Execution & Rollback Audit")
        st.dataframe(pd.DataFrame(executions), use_container_width=True, hide_index=True)
        sim_only = [e for e in executions if e["stage"] == "simulated"]
        if sim_only and can_approve:
            target_exec = st.selectbox(
                "Verify simulated execution",
                sim_only,
                format_func=lambda e: f"{e['execution_id']} ({e['incident_id']})",
            )
            v_notes = st.text_input("Verification notes", value="Latency returned below 250ms in simulated probe.")
            vc1, vc2 = st.columns(2)
            if vc1.button("Mark Verification PASSED"):
                verify_remediation(target_exec["execution_id"], target_exec["incident_id"], user.username, user.role, True, v_notes, DEFAULT_DB_PATH)
                st.rerun()
            if vc2.button("Mark FAILED & Simulate Rollback"):
                verify_remediation(target_exec["execution_id"], target_exec["incident_id"], user.username, user.role, False, v_notes, DEFAULT_DB_PATH)
                st.rerun()
