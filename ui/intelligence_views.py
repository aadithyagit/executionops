"""Advanced incident intelligence views: Explainability, KB RAG, Correlation, Dependency Graph, Simulator."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.auth import AuthenticatedUser
from src.correlation import correlate_incidents
from src.database import DEFAULT_DB_PATH, get_all_incidents, insert_audit_event, insert_incident, insert_recommendation
from src.dependencies import ServiceTopology
from src.explainability import build_explanation_report
from src.knowledge_base import KnowledgeBase
from src.models import AuditEvent, Incident
from src.recommendations import generate_recommendations
from src.simulator import list_scenarios, replay_scenario


def render_explainability_view() -> None:
    st.title("🧠 Explainable Incident Intelligence")
    st.markdown('<div class="sim-banner">Advisory Intelligence: deterministic rules produce hypotheses, never confirmed root causes.</div>', unsafe_allow_html=True)

    with st.form("explain_form"):
        title = st.text_input("Incident Title", placeholder="Checkout API latency spike after release")
        desc = st.text_area(
            "Incident Description",
            value="The database seems fine and CPU is normal, but the checkout API is slow and timing out.",
            height=100,
        )
        c1, c2, c3, c4, c5 = st.columns(5)
        severity = c1.selectbox("Severity", ["Critical", "High", "Medium", "Low"], index=1)
        err = c2.text_input("Error Rate % (optional)", value="")
        lat = c3.text_input("Latency ms (optional)", value="2800")
        users = c4.text_input("Affected Users (optional)", value="")
        impact = c5.text_input("Impact USD (optional)", value="")
        submitted = st.form_submit_button("Generate Explanation Report", type="primary")

    if submitted:
        def _opt_float(val: str):
            return float(val) if val.strip() else None

        def _opt_int(val: str):
            return int(val) if val.strip() else None

        try:
            report = build_explanation_report(
                description=desc,
                title=title,
                severity=severity,
                error_rate=_opt_float(err),
                avg_latency_ms=_opt_float(lat),
                affected_users=_opt_int(users),
                business_impact=_opt_float(impact),
            )
        except ValueError:
            st.error("Please enter valid numeric values for optional telemetry fields.")
            return

        m1, m2, m3 = st.columns(3)
        m1.metric("Primary Category", report.primary_category)
        m2.metric("Heuristic Confidence", f"{report.confidence_score:.2f} ({report.confidence_label})")
        m3.metric(
            "Risk Score" + (" (Provisional)" if report.is_provisional_risk else ""),
            f"{report.risk_score_total:.1f} / 100 ({report.risk_level})",
        )

        st.markdown(f"<div class='explanation-box'><b>Why this classification?</b><br>{report.classification_rationale}<br><br><b>Top Hypothesis:</b> {report.top_hypothesis}<br><i>{report.hypothesis_disclaimer}</i></div>", unsafe_allow_html=True)

        left, right = st.columns(2)
        with left:
            st.subheader("Supporting Evidence")
            for item in report.supporting_evidence or ["None"]:
                st.write(f"- {item}")
            st.subheader("Contradictory / Ruled-Out Evidence")
            for item in report.contradictory_evidence or ["None detected"]:
                st.write(f"- {item}")
            st.subheader("Missing Information")
            for item in report.missing_information or ["None"]:
                st.write(f"- {item}")

        with right:
            st.subheader("Uncertainty Notes")
            for note in report.uncertainty_notes:
                st.info(note)
            st.subheader("Why Alternative Causes Were Rejected")
            st.dataframe(pd.DataFrame(report.rejected_alternatives), use_container_width=True, hide_index=True)

        st.subheader("Risk Score Factor Contributions")
        st.dataframe(pd.DataFrame(report.risk_factor_contributions), use_container_width=True, hide_index=True)

        st.subheader("Recommended Next Actions")
        for action in report.recommended_next_actions:
            st.write(f"1. {action}")


def render_kb_view() -> None:
    st.title("📚 Historical Incident & Runbook Knowledge Base")
    st.caption("Local TF-IDF + cosine similarity retrieval with automatic keyword-overlap fallback (zero paid APIs).")

    query = st.text_input("Search runbooks and simulated historical incidents", value="PostgreSQL connection pool exhausted")
    c1, c2 = st.columns([2, 1])
    doc_type = c1.selectbox("Document Type", ["All", "runbook", "historical_incident"])
    force_kw = c2.checkbox("Force keyword fallback", value=False)

    kb = KnowledgeBase()
    if query.strip():
        hits = kb.search(
            query,
            top_k=5,
            doc_type=None if doc_type == "All" else doc_type,
            force_keyword=force_kw,
        )
        if not hits:
            st.warning("No matching runbooks or historical incidents found.")
        for hit in hits:
            with st.expander(f"{hit.title} — score {hit.score:.3f} ({hit.retrieval_mode})", expanded=True):
                st.caption(f"Source attribution: `{hit.attribution}` | Category: **{hit.category}**")
                st.write(hit.summary)
                st.markdown("**Resolution / Verification Steps:**")
                for step in hit.resolution_steps:
                    st.write(f"- {step}")

    with st.expander("Retrieval Evaluation (16 Labelled Smoke Queries)"):
        st.json(kb.evaluate_retrieval(top_k=3))


def render_correlation_view() -> None:
    st.title("🔗 Incident Correlation Engine")
    st.caption("Heuristic alert grouping by service, shared dependency, NLU category, time proximity, and symptom overlap.")
    threshold = st.slider("Minimum pair correlation score", 0.25, 0.90, 0.45, 0.05)
    window = st.slider("Time proximity window (minutes)", 30, 1440, 180, 30)

    incidents = get_all_incidents(DEFAULT_DB_PATH)
    links, clusters = correlate_incidents(incidents, threshold=threshold, window_minutes=window)

    st.metric("Correlation Clusters Found", len(clusters))
    if clusters:
        st.subheader("Grouped Incident Clusters")
        rows = [
            {
                "Cluster": c.cluster_id,
                "Primary Service": c.primary_service,
                "Incidents": ", ".join(c.incident_ids),
                "Max Pair Score": c.max_pair_score,
                "Shared Signals": " | ".join(c.shared_signals),
            }
            for c in clusters
        ]
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    else:
        st.info("No incident pairs crossed the selected threshold.")

    if links:
        with st.expander("Pairwise Correlation Links"):
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Incident A": lk.incident_a,
                            "Incident B": lk.incident_b,
                            "Score": lk.score,
                            "Rationale": "; ".join(lk.reasons),
                        }
                        for lk in links[:30]
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )
    st.caption("Limitation: correlation reflects temporal, topological, and lexical proximity — not verified single root cause.")


def render_dependencies_view() -> None:
    st.title("🕸 Service Dependency Graph & Blast Radius")
    st.markdown('<div class="sim-banner">Simulated Topology: estimates come from static synthetic dependency JSON, not live trace discovery.</div>', unsafe_allow_html=True)

    topo = ServiceTopology()
    c1, c2 = st.columns(2)
    target = c1.selectbox("Impacted Service", topo.list_services(), index=topo.list_services().index("orders-db"))
    severity = c2.selectbox("Incident Severity", ["Critical", "High", "Medium", "Low"], index=0)

    report = topo.analyze_blast_radius(target, severity=severity)
    m1, m2, m3 = st.columns(3)
    m1.metric("Upstream Services Potentially Impacted", len(report.upstream_impacted))
    m2.metric("Downstream Dependencies", len(report.downstream_dependencies))
    m3.metric("Estimated Blast Radius (Simulated)", f"{report.estimated_blast_radius_pct:.1f}%")

    st.plotly_chart(topo.build_plotly_figure(focus_service=target, severity=severity), use_container_width=True)
    c_up, c_dn = st.columns(2)
    c_up.write("**Upstream Callers at Risk:** " + (", ".join(report.upstream_impacted) or "None"))
    c_dn.write("**Downstream Dependencies:** " + (", ".join(report.downstream_dependencies) or "None"))


def render_simulator_view(user: AuthenticatedUser) -> None:
    st.title("🎮 Incident Replay & Simulation Mode")
    st.markdown('<div class="sim-banner">Synthetic Replay: no live infrastructure is affected. Switch role to operator/approver to persist replayed incidents.</div>', unsafe_allow_html=True)

    scenarios = list_scenarios()
    chosen_id = st.selectbox(
        "Select Synthetic Scenario",
        [s.scenario_id for s in scenarios],
        format_func=lambda sid: next(s.title for s in scenarios if s.scenario_id == sid),
    )

    if st.button("Replay Scenario Pipeline", type="primary"):
        result = replay_scenario(chosen_id)
        st.session_state["eo_last_replay"] = result

    replay = st.session_state.get("eo_last_replay")
    if replay and replay["scenario"].scenario_id == chosen_id:
        sc = replay["scenario"]
        exp = replay["explanation"]
        blast = replay["blast_radius"]

        st.subheader("Synthetic Timeline")
        for ev in sc.timeline_events:
            st.write(f"- {ev}")

        m1, m2, m3 = st.columns(3)
        m1.metric("Detected Category", exp.primary_category)
        m2.metric("Risk Score", f"{exp.risk_score_total:.1f} ({exp.risk_level})")
        m3.metric("Simulated Blast Radius", f"{blast.estimated_blast_radius_pct:.1f}%")

        st.info(f"Hypothesis: {exp.top_hypothesis}")
        st.write("**Top Runbook Recommendations:**")
        for hit in replay["kb_recommendations"]:
            st.write(f"- **{hit.title}** (`{hit.attribution}`, score {hit.score:.3f})")

        if user.has_permission("incidents:write"):
            if st.button("Persist Replayed Incident (is_demo=1)"):
                inc = Incident(
                    title=sc.title,
                    description=sc.description,
                    application=sc.application,
                    environment=sc.environment,
                    severity=sc.severity,
                    status="Open",
                    error_rate=sc.error_rate or 0.0,
                    avg_latency_ms=sc.avg_latency_ms or 0.0,
                    affected_users=sc.affected_users or 0,
                    business_impact=sc.business_impact or 0.0,
                    root_cause=exp.top_hypothesis,
                    recommended_remediation="Review runbooks and complete HITL approval workflow.",
                    assigned_owner=user.username,
                    risk_score=exp.risk_score_total,
                    risk_level=exp.risk_level,
                    is_demo=1,
                )
                insert_incident(inc.to_dict(), DEFAULT_DB_PATH)
                for rec in generate_recommendations(inc.to_dict(), exp.top_hypothesis)[:2]:
                    insert_recommendation(rec.to_dict(), DEFAULT_DB_PATH)
                insert_audit_event(
                    AuditEvent(
                        incident_id=inc.incident_id,
                        event_type="simulation_replay",
                        actor=f"{user.username} ({user.role})",
                        description=f"Persisted synthetic scenario '{sc.scenario_id}'.",
                    ).to_dict(),
                    DEFAULT_DB_PATH,
                )
                st.success(f"Saved simulated incident `{inc.incident_id}`.")
        else:
            st.caption("Sign in as `operator` or `approver` in the sidebar to persist replayed incidents.")
