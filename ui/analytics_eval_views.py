"""Operational reliability analytics, telemetry ingestion, and AI evaluation dashboard views."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from src.analytics import compute_operational_analytics
from src.auth import AuthenticatedUser
from src.database import DEFAULT_DB_PATH
from src.ingestion import (
    derive_alerts_from_telemetry,
    ingest_webhook_alert,
    parse_otel_metrics_json,
    parse_prometheus_text,
)

ROOT = Path(__file__).resolve().parent.parent
EVAL_RESULTS_PATH = ROOT / "data" / "eval_results.json"
EVAL_BASELINE_PATH = ROOT / "data" / "eval_results_baseline.json"
PROM_SAMPLE = ROOT / "data" / "sample_telemetry" / "prometheus_sample.txt"
OTEL_SAMPLE = ROOT / "data" / "sample_telemetry" / "otel_sample.json"


def render_operational_analytics_view() -> None:
    st.title("📈 Operational Reliability Analytics")
    data = compute_operational_analytics(DEFAULT_DB_PATH)
    st.markdown(f'<div class="sim-banner">Data Source: {data["data_source_label"]}</div>', unsafe_allow_html=True)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Incidents", data["total_incidents"])
    c2.metric("MTTD (min)", data["mttd_minutes"] if data["mttd_minutes"] is not None else "N/A")
    c3.metric("MTTA (min)", data["mtta_minutes"] if data["mtta_minutes"] is not None else "N/A")
    c4.metric("MTTR (hrs)", data["mttr_hours"] if data["mttr_hours"] is not None else "N/A")
    st.caption(data["metric_notes"])

    col_a, col_b = st.columns(2)
    if data["severity_distribution"]:
        df_sev = pd.DataFrame(list(data["severity_distribution"].items()), columns=["Severity", "Count"])
        col_a.plotly_chart(px.bar(df_sev, x="Severity", y="Count", title="Severity Distribution", template="plotly_dark"), use_container_width=True)
    if data["most_affected_services"]:
        df_svc = pd.DataFrame(data["most_affected_services"])
        col_b.plotly_chart(px.bar(df_svc, x="service", y="count", title="Most Affected Services", template="plotly_dark"), use_container_width=True)

    col_c, col_d = st.columns(2)
    if data["frequency_by_day"]:
        df_day = pd.DataFrame(list(data["frequency_by_day"].items()), columns=["Date", "Incidents"])
        col_c.plotly_chart(px.line(df_day, x="Date", y="Incidents", title="Incident Frequency Over Time", template="plotly_dark"), use_container_width=True)
    if data["recommendation_outcomes"]:
        df_rec = pd.DataFrame(list(data["recommendation_outcomes"].items()), columns=["Outcome", "Count"])
        col_d.plotly_chart(px.pie(df_rec, names="Outcome", values="Count", title="Recommendation Outcomes", template="plotly_dark"), use_container_width=True)

    if data["recurring_services"]:
        st.subheader("Recurring Services (2+ Incidents)")
        st.dataframe(pd.DataFrame(data["recurring_services"]), use_container_width=True, hide_index=True)


def render_ai_eval_view() -> None:
    st.title("🧪 AI Reliability & Evaluation Dashboard")
    if not EVAL_RESULTS_PATH.exists():
        st.warning("Run `python scripts/evaluate_nlu.py` to generate evaluation results.")
        return

    res = json.loads(EVAL_RESULTS_PATH.read_text(encoding="utf-8"))
    ds = res["dataset_summary"]
    st.caption(
        f"Evaluated on **{ds['total_samples']} labelled synthetic SRE incidents** "
        f"({ds['categorized_samples']} categorized incl. {ds['negation_samples']} negation cases, "
        f"{ds['vague_samples']} vague cases) · Timestamp: `{res['evaluated_at_utc']}`"
    )

    rows = []
    for name, m in res["models"].items():
        rows.append(
            {
                "Approach": name,
                "Accuracy": f"{m['accuracy'] * 100:.2f}%",
                "Macro-F1": f"{m['macro_f1']:.4f}",
                "Mean Latency (ms)": m["latency_ms"]["mean"],
                "p95 Latency (ms)": m["latency_ms"]["p95"],
                "External API Cost": "$0 (Local)",
            }
        )
    st.subheader("Model Comparison")
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    if EVAL_BASELINE_PATH.exists():
        base = json.loads(EVAL_BASELINE_PATH.read_text(encoding="utf-8"))["models"]["deterministic_nlu"]
        curr = res["models"]["deterministic_nlu"]
        b1, b2, b3 = st.columns(3)
        b1.metric("Deterministic NLU Accuracy (Post-Fix)", f"{curr['accuracy']*100:.2f}%", f"{(curr['accuracy']-base['accuracy'])*100:+.2f} pp vs baseline")
        b2.metric("Macro-F1 (Post-Fix)", f"{curr['macro_f1']:.4f}", f"{curr['macro_f1']-base['macro_f1']:+.4f} vs baseline")
        b3.metric("Vague Input Detection", f"{res['vague_input_detection']['rate']*100:.1f}%", f"{res['vague_input_detection']['detected']}/{res['vague_input_detection']['total']}")

    st.subheader("Per-Category Performance (Deterministic NLU)")
    per_cat = [
        {"Category": cat, **vals}
        for cat, vals in res["models"]["deterministic_nlu"]["per_category"].items()
    ]
    st.dataframe(pd.DataFrame(per_cat), use_container_width=True, hide_index=True)

    st.subheader("Knowledge Base Retrieval Evaluation")
    st.dataframe(pd.DataFrame([{"Mode": k, **v} for k, v in res["knowledge_base_retrieval"].items()]), use_container_width=True, hide_index=True)

    st.subheader(f"Residual Failure Cases ({res['failure_count']} Remaining — Honestly Reported)")
    if res["failure_cases"]:
        st.dataframe(pd.DataFrame(res["failure_cases"]), use_container_width=True, hide_index=True)

    st.caption(
        "Honesty Note: Lexicon improvements were guided by inspecting the initial baseline failures; "
        "results therefore reflect post-refinement performance on this synthetic suite, not a blind production holdout."
    )


def render_telemetry_ingest_view(user: AuthenticatedUser) -> None:
    st.title("📡 Webhook & Telemetry Ingestion")
    st.caption("Parse sample Prometheus/OpenTelemetry metrics or submit idempotent alert webhooks.")

    fmt = st.radio("Input Format", ["Prometheus Text", "OpenTelemetry JSON"], horizontal=True)
    if fmt == "Prometheus Text":
        default_txt = PROM_SAMPLE.read_text(encoding="utf-8") if PROM_SAMPLE.exists() else ""
        raw = st.text_area("Prometheus Exposition Payload", value=default_txt, height=180)
        if st.button("Parse Prometheus Metrics"):
            samples = parse_prometheus_text(raw)
            alerts = derive_alerts_from_telemetry(samples)
            st.success(f"Parsed {len(samples)} sample(s); detected {len(alerts)} threshold breach alert(s).")
            if alerts:
                st.dataframe(pd.DataFrame(alerts), use_container_width=True, hide_index=True)
                if user.has_permission("telemetry:ingest") and st.button("Ingest Alerts Idempotently"):
                    out = [ingest_webhook_alert(a, source="telemetry:prometheus", actor=user.username, db_path=DEFAULT_DB_PATH) for a in alerts]
                    st.json(out)
    else:
        default_json = OTEL_SAMPLE.read_text(encoding="utf-8") if OTEL_SAMPLE.exists() else "{}"
        raw = st.text_area("OpenTelemetry OTLP/JSON Payload", value=default_json, height=220)
        if st.button("Parse OpenTelemetry Metrics"):
            try:
                payload = json.loads(raw)
            except ValueError as exc:
                st.error(f"Invalid JSON: {exc}")
                return
            samples = parse_otel_metrics_json(payload)
            alerts = derive_alerts_from_telemetry(samples)
            st.success(f"Parsed {len(samples)} datapoint(s); detected {len(alerts)} threshold breach alert(s).")
            if alerts:
                st.dataframe(pd.DataFrame(alerts), use_container_width=True, hide_index=True)
