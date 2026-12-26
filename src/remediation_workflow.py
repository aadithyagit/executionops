"""
remediation_workflow.py — Controlled Human-in-the-Loop remediation lifecycle.

Lifecycle stages:
  Detect -> Analyse -> Recommend -> Approve -> Simulate Action -> Verify -> Audit

Strictly advisory/simulated: NEVER executes destructive shell, cloud, or DB commands.
Supports approval decisions, rejected recommendations, simulated execution,
verification checklists, and simulated rollback.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from src.auth import has_role_permission
from src.database import (
    DEFAULT_DB_PATH,
    db_connection,
    insert_approval,
    insert_audit_event,
    update_recommendation_status,
)
from src.models import ApprovalRecord, AuditEvent

LIFECYCLE_STAGES = [
    "Detect",
    "Analyse",
    "Recommend",
    "Approve",
    "Simulate Action",
    "Verify",
    "Audit",
]


def ensure_remediation_table(db_path: Path = DEFAULT_DB_PATH) -> None:
    with db_connection(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS remediation_executions (
                execution_id    TEXT PRIMARY KEY,
                rec_id          TEXT NOT NULL REFERENCES recommendations(rec_id),
                incident_id     TEXT NOT NULL REFERENCES incidents(incident_id),
                stage           TEXT NOT NULL,
                actor           TEXT NOT NULL,
                simulation_mode INTEGER NOT NULL DEFAULT 1,
                outcome         TEXT NOT NULL DEFAULT '',
                rollback_notes  TEXT NOT NULL DEFAULT '',
                created_at      TEXT NOT NULL
            )
            """
        )


def decide_recommendation(
    rec_id: str,
    incident_id: str,
    decision: str,
    actor: str,
    role: str,
    comments: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> ApprovalRecord:
    """Record an RBAC-checked approval or rejection decision."""
    if not has_role_permission(role, "recommendations:approve"):
        raise PermissionError(f"Role '{role}' is not authorized to approve or reject recommendations.")
    if decision not in {"Approved", "Rejected", "Changes Requested"}:
        raise ValueError(f"Invalid decision '{decision}'.")

    record = ApprovalRecord(
        rec_id=rec_id,
        incident_id=incident_id,
        decision=decision,
        decision_maker=f"{actor} ({role})",
        comments=comments.strip(),
    )
    insert_approval(record.to_dict(), db_path)
    update_recommendation_status(rec_id, decision, db_path)
    insert_audit_event(
        AuditEvent(
            incident_id=incident_id,
            event_type="approval",
            actor=f"{actor} ({role})",
            description=f"Recommendation {rec_id} marked '{decision}'. {comments.strip()}".strip(),
        ).to_dict(),
        db_path,
    )
    return record


def simulate_remediation_action(
    rec_id: str,
    incident_id: str,
    actor: str,
    role: str,
    action_label: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> dict:
    """Run a dry-run simulated remediation ONLY after recommendation approval."""
    if not has_role_permission(role, "remediation:simulate"):
        raise PermissionError(f"Role '{role}' is not authorized to simulate remediation actions.")
    ensure_remediation_table(db_path)

    with db_connection(db_path) as conn:
        rec = conn.execute("SELECT status FROM recommendations WHERE rec_id = ?", (rec_id,)).fetchone()
        if not rec:
            raise ValueError(f"Recommendation '{rec_id}' not found.")
        if rec["status"] != "Approved":
            raise ValueError(
                f"Cannot simulate action before approval (current status: {rec['status']})."
            )
        exec_id = f"SIM-{uuid.uuid4().hex[:8].upper()}"
        now_iso = datetime.now(timezone.utc).isoformat()
        outcome = (
            f"DRY-RUN ONLY: Simulated '{action_label}' safely with zero live infrastructure changes."
        )
        conn.execute(
            """
            INSERT INTO remediation_executions
                (execution_id, rec_id, incident_id, stage, actor, simulation_mode, outcome, rollback_notes, created_at)
            VALUES (?, ?, ?, 'simulated', ?, 1, ?, '', ?)
            """,
            (exec_id, rec_id, incident_id, f"{actor} ({role})", outcome, now_iso),
        )
    insert_audit_event(
        AuditEvent(
            incident_id=incident_id,
            event_type="remediation_simulated",
            actor=f"{actor} ({role})",
            description=f"{exec_id}: {outcome}",
        ).to_dict(),
        db_path,
    )
    return {
        "execution_id": exec_id,
        "rec_id": rec_id,
        "incident_id": incident_id,
        "stage": "simulated",
        "simulation_mode": True,
        "outcome": outcome,
        "created_at": now_iso,
    }


def verify_remediation(
    execution_id: str,
    incident_id: str,
    actor: str,
    role: str,
    passed: bool,
    notes: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> dict:
    """Record simulated verification outcome (or trigger rollback simulation if failed)."""
    if not has_role_permission(role, "remediation:simulate"):
        raise PermissionError(f"Role '{role}' is not authorized to verify remediation executions.")
    ensure_remediation_table(db_path)

    stage = "verified" if passed else "rolled_back"
    outcome = (
        f"Verification PASSED (simulated): {notes}".strip()
        if passed
        else f"Verification FAILED — rollback SIMULATED safely: {notes}".strip()
    )
    rollback_notes = "" if passed else (notes or "Simulated rollback restored prior baseline state.")
    now_iso = datetime.now(timezone.utc).isoformat()

    with db_connection(db_path) as conn:
        row = conn.execute(
            "SELECT rec_id FROM remediation_executions WHERE execution_id = ?",
            (execution_id,),
        ).fetchone()
        if not row:
            raise ValueError(f"Execution '{execution_id}' not found.")
        conn.execute(
            """
            UPDATE remediation_executions
            SET stage = ?, outcome = ?, rollback_notes = ?
            WHERE execution_id = ?
            """,
            (stage, outcome, rollback_notes, execution_id),
        )

    insert_audit_event(
        AuditEvent(
            incident_id=incident_id,
            event_type=f"remediation_{stage}",
            actor=f"{actor} ({role})",
            description=f"{execution_id}: {outcome}",
        ).to_dict(),
        db_path,
    )
    return {
        "execution_id": execution_id,
        "stage": stage,
        "outcome": outcome,
        "rollback_notes": rollback_notes,
        "updated_at": now_iso,
    }


def get_executions_for_incident(
    incident_id: Optional[str] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> List[dict]:
    ensure_remediation_table(db_path)
    with db_connection(db_path) as conn:
        if incident_id:
            rows = conn.execute(
                "SELECT * FROM remediation_executions WHERE incident_id = ? ORDER BY created_at DESC",
                (incident_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM remediation_executions ORDER BY created_at DESC"
            ).fetchall()
    return [dict(r) for r in rows]
