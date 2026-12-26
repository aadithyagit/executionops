"""
analytics.py — Operational reliability analytics for ExecutionOps.

Computes incident frequency, severity distribution, MTTD/MTTA/MTTR estimates,
recurring incidents, top affected services, and recommendation outcomes.
Always labels whether metrics come from simulated demo data or mixed records.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from src.database import (
    DEFAULT_DB_PATH,
    get_all_approvals,
    get_all_incidents,
    get_all_audit_events,
    db_connection,
)


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def compute_operational_analytics(db_path: Path = DEFAULT_DB_PATH) -> dict:
    """Compute operational metrics with explicit simulation attribution."""
    incidents = get_all_incidents(db_path)
    approvals = get_all_approvals(db_path)
    audit_events = get_all_audit_events(limit=2000, db_path=db_path)

    if not incidents:
        return {
            "data_source_label": "Empty database (no simulated or user incidents)",
            "total_incidents": 0,
            "demo_incidents": 0,
            "user_incidents": 0,
            "severity_distribution": {},
            "status_distribution": {},
            "frequency_by_day": {},
            "most_affected_services": [],
            "recurring_services": [],
            "recommendation_outcomes": {},
            "mttd_minutes": None,
            "mtta_minutes": None,
            "mttr_hours": None,
            "metric_notes": "Seed demo data or ingest incidents to populate metrics.",
        }

    demo_cnt = sum(1 for i in incidents if int(i.get("is_demo", 0)) == 1)
    user_cnt = len(incidents) - demo_cnt
    if demo_cnt == len(incidents):
        source_label = "SIMULATED DEMO DATA (synthetic timestamps & metrics)"
    elif user_cnt == len(incidents):
        source_label = "USER-CREATED RECORDS (local environment)"
    else:
        source_label = f"MIXED ({demo_cnt} simulated demo, {user_cnt} user-created)"

    sev_dist = dict(Counter(i.get("severity", "Unknown") for i in incidents))
    status_dist = dict(Counter(i.get("status", "Unknown") for i in incidents))
    freq_by_day = dict(sorted(Counter(str(i.get("created_at", ""))[:10] for i in incidents if i.get("created_at")).items()))

    svc_counter = Counter(i.get("application", "Unknown") for i in incidents)
    most_affected = [{"service": svc, "count": cnt} for svc, cnt in svc_counter.most_common(10)]
    recurring = [{"service": svc, "count": cnt} for svc, cnt in svc_counter.most_common() if cnt >= 2]

    # Recommendation outcomes from approval_decisions
    rec_outcomes: Dict[str, int] = dict(Counter(a.get("decision", "Unknown") for a in approvals))

    # Include pending recommendation count
    with db_connection(db_path) as conn:
        pending_row = conn.execute("SELECT COUNT(*) AS cnt FROM recommendations WHERE status = 'Pending'").fetchone()
        pending_cnt = int(pending_row["cnt"]) if pending_row else 0
    if pending_cnt:
        rec_outcomes["Pending"] = pending_cnt

    # MTTD: modeled from simulated detection lag when timestamps exist; else None (not fabricated)
    # MTTA: average delta from incident.created_at to first status_change/approval event
    # MTTR: average delta from created_at to updated_at for Resolved/Closed incidents
    created_map = {i["incident_id"]: _parse_dt(i.get("created_at")) for i in incidents}
    first_ack: Dict[str, datetime] = {}
    for ev in sorted(audit_events, key=lambda e: str(e.get("occurred_at", ""))):
        iid = ev.get("incident_id")
        if iid not in created_map or iid in first_ack:
            continue
        if ev.get("event_type") in {"status_change", "approval", "acknowledged"}:
            dt = _parse_dt(ev.get("occurred_at"))
            c_dt = created_map[iid]
            if dt and c_dt and dt >= c_dt:
                first_ack[iid] = dt

    mtta_mins: List[float] = [
        (ack_dt - created_map[iid]).total_seconds() / 60.0
        for iid, ack_dt in first_ack.items()
        if created_map[iid] is not None
    ]

    mttr_hrs: List[float] = []
    for inc in incidents:
        if inc.get("status") in {"Resolved", "Closed"}:
            c_dt = _parse_dt(inc.get("created_at"))
            u_dt = _parse_dt(inc.get("updated_at"))
            if c_dt and u_dt and u_dt >= c_dt:
                mttr_hrs.append((u_dt - c_dt).total_seconds() / 3600.0)

    # Honest MTTD: derived only if alert webhook received_at metadata exists; otherwise reported transparently
    mttd_minutes: Optional[float] = None
    with db_connection(db_path) as conn:
        has_webhooks = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='ingested_webhooks'"
        ).fetchone()
        if has_webhooks:
            rows = conn.execute(
                "SELECT incident_id, received_at FROM ingested_webhooks WHERE incident_id IS NOT NULL"
            ).fetchall()
            deltas = []
            for r in rows:
                c_dt = created_map.get(r["incident_id"])
                r_dt = _parse_dt(r["received_at"])
                if c_dt and r_dt:
                    deltas.append(abs((c_dt - r_dt).total_seconds()) / 60.0)
            if deltas:
                mttd_minutes = round(sum(deltas) / len(deltas), 2)

    return {
        "data_source_label": source_label,
        "total_incidents": len(incidents),
        "demo_incidents": demo_cnt,
        "user_incidents": user_cnt,
        "severity_distribution": sev_dist,
        "status_distribution": status_dist,
        "frequency_by_day": freq_by_day,
        "most_affected_services": most_affected,
        "recurring_services": recurring,
        "recommendation_outcomes": rec_outcomes,
        "mttd_minutes": mttd_minutes,
        "mtta_minutes": round(sum(mtta_mins) / len(mtta_mins), 2) if mtta_mins else None,
        "mttr_hours": round(sum(mttr_hrs) / len(mttr_hrs), 2) if mttr_hrs else None,
        "metric_notes": (
            "MTTD is computed strictly from webhook ingestion timestamps (None when absent — never invented). "
            "MTTA/MTTR reflect local DB timestamps."
        ),
    }
