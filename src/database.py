"""
database.py — SQLite persistence layer for ExecutionOps.

Design principles:
- Parameterized queries only (no string interpolation in SQL).
- Transactions for multi-step writes.
- Automatic schema initialization on first run.
- Separate DB concern from business logic and UI.
"""

from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Generator, List, Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DEFAULT_DB_PATH = Path(__file__).parent.parent / "data" / "executionops.db"

# ---------------------------------------------------------------------------
# Schema DDL
# ---------------------------------------------------------------------------

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS incidents (
    incident_id         TEXT PRIMARY KEY,
    title               TEXT NOT NULL,
    description         TEXT NOT NULL,
    application         TEXT NOT NULL,
    environment         TEXT NOT NULL,
    severity            TEXT NOT NULL,
    status              TEXT NOT NULL DEFAULT 'Open',
    error_rate          REAL NOT NULL DEFAULT 0.0,
    avg_latency_ms      REAL NOT NULL DEFAULT 0.0,
    affected_users      INTEGER NOT NULL DEFAULT 0,
    business_impact     REAL NOT NULL DEFAULT 0.0,
    root_cause          TEXT NOT NULL DEFAULT '',
    recommended_remediation TEXT NOT NULL DEFAULT '',
    assigned_owner      TEXT NOT NULL DEFAULT '',
    resolution_notes    TEXT NOT NULL DEFAULT '',
    risk_score          REAL NOT NULL DEFAULT 0.0,
    risk_level          TEXT NOT NULL DEFAULT 'Low',
    is_demo             INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_incidents_status   ON incidents(status);
CREATE INDEX IF NOT EXISTS idx_incidents_severity ON incidents(severity);
CREATE INDEX IF NOT EXISTS idx_incidents_env      ON incidents(environment);
CREATE INDEX IF NOT EXISTS idx_incidents_created  ON incidents(created_at);

CREATE TABLE IF NOT EXISTS recommendations (
    rec_id              TEXT PRIMARY KEY,
    incident_id         TEXT NOT NULL REFERENCES incidents(incident_id),
    action              TEXT NOT NULL,
    reason              TEXT NOT NULL,
    expected_benefit    TEXT NOT NULL,
    risk_level          TEXT NOT NULL,
    requires_approval   INTEGER NOT NULL DEFAULT 1,
    verification_steps  TEXT NOT NULL DEFAULT '',
    status              TEXT NOT NULL DEFAULT 'Pending',
    created_at          TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_recs_incident ON recommendations(incident_id);
CREATE INDEX IF NOT EXISTS idx_recs_status   ON recommendations(status);

CREATE TABLE IF NOT EXISTS approval_decisions (
    approval_id         TEXT PRIMARY KEY,
    rec_id              TEXT NOT NULL REFERENCES recommendations(rec_id),
    incident_id         TEXT NOT NULL REFERENCES incidents(incident_id),
    decision            TEXT NOT NULL,
    decision_maker      TEXT NOT NULL,
    comments            TEXT NOT NULL DEFAULT '',
    decided_at          TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_approvals_rec      ON approval_decisions(rec_id);
CREATE INDEX IF NOT EXISTS idx_approvals_incident ON approval_decisions(incident_id);

CREATE TABLE IF NOT EXISTS status_history (
    history_id          TEXT PRIMARY KEY,
    incident_id         TEXT NOT NULL REFERENCES incidents(incident_id),
    from_status         TEXT NOT NULL,
    to_status           TEXT NOT NULL,
    changed_by          TEXT NOT NULL,
    notes               TEXT NOT NULL DEFAULT '',
    changed_at          TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_history_incident ON status_history(incident_id);

CREATE TABLE IF NOT EXISTS audit_events (
    event_id            TEXT PRIMARY KEY,
    incident_id         TEXT NOT NULL REFERENCES incidents(incident_id),
    event_type          TEXT NOT NULL,
    actor               TEXT NOT NULL,
    description         TEXT NOT NULL,
    occurred_at         TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_incident   ON audit_events(incident_id);
CREATE INDEX IF NOT EXISTS idx_audit_type       ON audit_events(event_type);
CREATE INDEX IF NOT EXISTS idx_audit_occurred   ON audit_events(occurred_at);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

# ---------------------------------------------------------------------------
# Connection management
# ---------------------------------------------------------------------------

def get_connection(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open and return a sqlite3 connection with row factory."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def db_connection(db_path: Path = DEFAULT_DB_PATH) -> Generator[sqlite3.Connection, None, None]:
    """Context manager that yields a connection and commits/rolls back."""
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Initialization
# ---------------------------------------------------------------------------

def initialize_database(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Create all tables and indexes if they don't exist."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = get_connection(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        # Dynamic migration: ensure is_demo column exists for older database files
        try:
            conn.execute("ALTER TABLE incidents ADD COLUMN is_demo INTEGER NOT NULL DEFAULT 0")
        except sqlite3.OperationalError:
            pass  # Column already present
        conn.commit()
        logger.info("Database initialized at %s", db_path)
    finally:
        conn.close()


def is_sample_data_loaded(db_path: Path = DEFAULT_DB_PATH) -> bool:
    """Return True if sample incidents have already been inserted."""
    with db_connection(db_path) as conn:
        row = conn.execute(
            "SELECT value FROM meta WHERE key = 'sample_data_loaded'"
        ).fetchone()
        return row is not None and row["value"] == "1"


def mark_sample_data_loaded(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Set the flag that prevents duplicate sample data insertion."""
    with db_connection(db_path) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES('sample_data_loaded','1')"
        )


def reset_demo_data(db_path: Path = DEFAULT_DB_PATH) -> None:
    """
    Drop all rows from all tables and reset the sample-data flag.

    CAUTION: This deletes all incidents, recommendations, approvals,
    status history, and audit events.  Use only for demo resets.
    """
    with db_connection(db_path) as conn:
        conn.execute("DELETE FROM audit_events")
        conn.execute("DELETE FROM status_history")
        conn.execute("DELETE FROM approval_decisions")
        conn.execute("DELETE FROM recommendations")
        conn.execute("DELETE FROM incidents")
        conn.execute("DELETE FROM meta WHERE key='sample_data_loaded'")
    logger.info("Demo data reset complete.")


# ---------------------------------------------------------------------------
# Incident CRUD
# ---------------------------------------------------------------------------

def insert_incident(incident_dict: dict, db_path: Path = DEFAULT_DB_PATH) -> None:
    data = dict(incident_dict)
    if "is_demo" not in data:
        data["is_demo"] = 0
    sql = """
    INSERT INTO incidents (
        incident_id, title, description, application, environment,
        severity, status, error_rate, avg_latency_ms, affected_users,
        business_impact, root_cause, recommended_remediation,
        assigned_owner, resolution_notes, risk_score, risk_level,
        is_demo, created_at, updated_at
    ) VALUES (
        :incident_id, :title, :description, :application, :environment,
        :severity, :status, :error_rate, :avg_latency_ms, :affected_users,
        :business_impact, :root_cause, :recommended_remediation,
        :assigned_owner, :resolution_notes, :risk_score, :risk_level,
        :is_demo, :created_at, :updated_at
    )
    """
    with db_connection(db_path) as conn:
        conn.execute(sql, data)
    logger.debug("Inserted incident %s", incident_dict.get("incident_id"))


def get_all_incidents(db_path: Path = DEFAULT_DB_PATH) -> List[dict]:
    with db_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM incidents ORDER BY created_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def get_incident_by_id(incident_id: str, db_path: Path = DEFAULT_DB_PATH) -> Optional[dict]:
    with db_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM incidents WHERE incident_id = ?", (incident_id,)
        ).fetchone()
    return dict(row) if row else None


def update_incident(incident_id: str, updates: dict, db_path: Path = DEFAULT_DB_PATH) -> None:
    """Update arbitrary columns on an incident row."""
    from datetime import datetime
    updates["updated_at"] = datetime.utcnow().isoformat()
    updates["incident_id"] = incident_id
    set_clause = ", ".join(
        f"{k} = :{k}" for k in updates if k != "incident_id"
    )
    sql = f"UPDATE incidents SET {set_clause} WHERE incident_id = :incident_id"
    with db_connection(db_path) as conn:
        conn.execute(sql, updates)
    logger.debug("Updated incident %s: %s", incident_id, list(updates.keys()))


def search_incidents(
    severity: Optional[str] = None,
    status: Optional[str] = None,
    environment: Optional[str] = None,
    application: Optional[str] = None,
    keyword: Optional[str] = None,
    is_demo: Optional[int] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> List[dict]:
    """Filter incidents by optional criteria."""
    conditions: list[str] = []
    params: list[Any] = []

    if severity and severity != "All":
        conditions.append("severity = ?")
        params.append(severity)
    if status and status != "All":
        conditions.append("status = ?")
        params.append(status)
    if environment and environment != "All":
        conditions.append("environment = ?")
        params.append(environment)
    if application and application != "All":
        conditions.append("application = ?")
        params.append(application)
    if is_demo is not None:
        conditions.append("is_demo = ?")
        params.append(is_demo)
    if keyword:
        conditions.append("(title LIKE ? OR description LIKE ? OR application LIKE ?)")
        kw = f"%{keyword}%"
        params.extend([kw, kw, kw])

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    sql = f"SELECT * FROM incidents {where} ORDER BY created_at DESC"

    with db_connection(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Recommendations CRUD
# ---------------------------------------------------------------------------

def insert_recommendation(rec_dict: dict, db_path: Path = DEFAULT_DB_PATH) -> None:
    sql = """
    INSERT INTO recommendations (
        rec_id, incident_id, action, reason, expected_benefit,
        risk_level, requires_approval, verification_steps, status, created_at
    ) VALUES (
        :rec_id, :incident_id, :action, :reason, :expected_benefit,
        :risk_level, :requires_approval, :verification_steps, :status, :created_at
    )
    """
    with db_connection(db_path) as conn:
        conn.execute(sql, rec_dict)


def get_recommendations_for_incident(
    incident_id: str, db_path: Path = DEFAULT_DB_PATH
) -> List[dict]:
    with db_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM recommendations WHERE incident_id = ? ORDER BY created_at",
            (incident_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_pending_recommendations(db_path: Path = DEFAULT_DB_PATH) -> List[dict]:
    with db_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT r.*, i.title as incident_title, i.severity "
            "FROM recommendations r "
            "JOIN incidents i ON r.incident_id = i.incident_id "
            "WHERE r.status = 'Pending' "
            "ORDER BY r.created_at"
        ).fetchall()
    return [dict(r) for r in rows]


def update_recommendation_status(
    rec_id: str, status: str, db_path: Path = DEFAULT_DB_PATH
) -> None:
    with db_connection(db_path) as conn:
        conn.execute(
            "UPDATE recommendations SET status = ? WHERE rec_id = ?",
            (status, rec_id),
        )


# ---------------------------------------------------------------------------
# Approval decisions
# ---------------------------------------------------------------------------

def insert_approval(approval_dict: dict, db_path: Path = DEFAULT_DB_PATH) -> None:
    sql = """
    INSERT INTO approval_decisions (
        approval_id, rec_id, incident_id, decision, decision_maker,
        comments, decided_at
    ) VALUES (
        :approval_id, :rec_id, :incident_id, :decision, :decision_maker,
        :comments, :decided_at
    )
    """
    with db_connection(db_path) as conn:
        conn.execute(sql, approval_dict)


def get_approvals_for_incident(
    incident_id: str, db_path: Path = DEFAULT_DB_PATH
) -> List[dict]:
    with db_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM approval_decisions WHERE incident_id = ? ORDER BY decided_at",
            (incident_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_all_approvals(db_path: Path = DEFAULT_DB_PATH) -> List[dict]:
    with db_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM approval_decisions ORDER BY decided_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Status history
# ---------------------------------------------------------------------------

def insert_status_history(history_dict: dict, db_path: Path = DEFAULT_DB_PATH) -> None:
    sql = """
    INSERT INTO status_history (
        history_id, incident_id, from_status, to_status,
        changed_by, notes, changed_at
    ) VALUES (
        :history_id, :incident_id, :from_status, :to_status,
        :changed_by, :notes, :changed_at
    )
    """
    with db_connection(db_path) as conn:
        conn.execute(sql, history_dict)


def get_status_history(
    incident_id: str, db_path: Path = DEFAULT_DB_PATH
) -> List[dict]:
    with db_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM status_history WHERE incident_id = ? ORDER BY changed_at",
            (incident_id,),
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Audit events
# ---------------------------------------------------------------------------

def insert_audit_event(event_dict: dict, db_path: Path = DEFAULT_DB_PATH) -> None:
    sql = """
    INSERT INTO audit_events (
        event_id, incident_id, event_type, actor, description, occurred_at
    ) VALUES (
        :event_id, :incident_id, :event_type, :actor, :description, :occurred_at
    )
    """
    with db_connection(db_path) as conn:
        conn.execute(sql, event_dict)


def get_audit_events_for_incident(
    incident_id: str, db_path: Path = DEFAULT_DB_PATH
) -> List[dict]:
    with db_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM audit_events WHERE incident_id = ? ORDER BY occurred_at",
            (incident_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_all_audit_events(
    limit: int = 500, db_path: Path = DEFAULT_DB_PATH
) -> List[dict]:
    with db_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM audit_events ORDER BY occurred_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Aggregate / dashboard queries
# ---------------------------------------------------------------------------

def get_incident_counts_by_status(db_path: Path = DEFAULT_DB_PATH) -> dict:
    with db_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT status, COUNT(*) as cnt FROM incidents GROUP BY status"
        ).fetchall()
    return {r["status"]: r["cnt"] for r in rows}


def get_incident_counts_by_severity(db_path: Path = DEFAULT_DB_PATH) -> dict:
    with db_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT severity, COUNT(*) as cnt FROM incidents GROUP BY severity"
        ).fetchall()
    return {r["severity"]: r["cnt"] for r in rows}


def get_distinct_applications(db_path: Path = DEFAULT_DB_PATH) -> List[str]:
    with db_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT DISTINCT application FROM incidents ORDER BY application"
        ).fetchall()
    return [r["application"] for r in rows]


def compute_mean_time_to_resolution(db_path: Path = DEFAULT_DB_PATH) -> Optional[float]:
    """Return MTTR in hours, or None if no resolved incidents."""
    with db_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT created_at, updated_at FROM incidents
            WHERE status IN ('Resolved','Closed')
            """
        ).fetchall()
    if not rows:
        return None
    from datetime import datetime
    durations = []
    for r in rows:
        try:
            created = datetime.fromisoformat(r["created_at"])
            updated = datetime.fromisoformat(r["updated_at"])
            hours = (updated - created).total_seconds() / 3600
            if hours >= 0:
                durations.append(hours)
        except Exception:
            pass
    return sum(durations) / len(durations) if durations else None
