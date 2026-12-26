"""
models.py — Typed dataclasses for ExecutionOps core domain objects.

Provides the data structures shared across database, scoring,
root-cause analysis, and the Streamlit UI layers.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional


# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------

class Severity(str, Enum):
    CRITICAL = "Critical"
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class Environment(str, Enum):
    PRODUCTION = "Production"
    STAGING = "Staging"
    DEVELOPMENT = "Development"


class IncidentStatus(str, Enum):
    OPEN = "Open"
    INVESTIGATING = "Investigating"
    AWAITING_APPROVAL = "Awaiting Approval"
    APPROVED = "Approved"
    RESOLVED = "Resolved"
    CLOSED = "Closed"


class RiskLevel(str, Enum):
    CRITICAL = "Critical"
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class ApprovalDecision(str, Enum):
    APPROVED = "Approved"
    REJECTED = "Rejected"
    CHANGES_REQUESTED = "Changes Requested"


class RecommendationRisk(str, Enum):
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


# ---------------------------------------------------------------------------
# Valid status transitions
# ---------------------------------------------------------------------------

VALID_TRANSITIONS: dict[IncidentStatus, List[IncidentStatus]] = {
    IncidentStatus.OPEN: [IncidentStatus.INVESTIGATING, IncidentStatus.CLOSED],
    IncidentStatus.INVESTIGATING: [
        IncidentStatus.AWAITING_APPROVAL,
        IncidentStatus.RESOLVED,
        IncidentStatus.OPEN,
    ],
    IncidentStatus.AWAITING_APPROVAL: [
        IncidentStatus.APPROVED,
        IncidentStatus.INVESTIGATING,
    ],
    IncidentStatus.APPROVED: [IncidentStatus.RESOLVED],
    IncidentStatus.RESOLVED: [IncidentStatus.CLOSED, IncidentStatus.OPEN],
    IncidentStatus.CLOSED: [],
}


def is_valid_transition(current: IncidentStatus, next_status: IncidentStatus) -> bool:
    """Return True if the status transition is permitted."""
    return next_status in VALID_TRANSITIONS.get(current, [])


# ---------------------------------------------------------------------------
# Core dataclasses
# ---------------------------------------------------------------------------

@dataclass
class Incident:
    """Represents a single operational incident."""

    title: str
    description: str
    application: str
    environment: str
    severity: str
    status: str
    error_rate: float          # percentage, e.g. 12.5
    avg_latency_ms: float      # milliseconds
    affected_users: int
    business_impact: float     # estimated USD impact
    root_cause: str
    recommended_remediation: str
    assigned_owner: str
    resolution_notes: str = ""
    incident_id: str = field(default_factory=lambda: f"INC-{uuid.uuid4().hex[:8].upper()}")
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    risk_score: float = 0.0
    risk_level: str = RiskLevel.LOW.value
    is_demo: int = 0

    def to_dict(self) -> dict:
        return {
            "incident_id": self.incident_id,
            "title": self.title,
            "description": self.description,
            "application": self.application,
            "environment": self.environment,
            "severity": self.severity,
            "status": self.status,
            "error_rate": self.error_rate,
            "avg_latency_ms": self.avg_latency_ms,
            "affected_users": self.affected_users,
            "business_impact": self.business_impact,
            "root_cause": self.root_cause,
            "recommended_remediation": self.recommended_remediation,
            "assigned_owner": self.assigned_owner,
            "resolution_notes": self.resolution_notes,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "risk_score": self.risk_score,
            "risk_level": self.risk_level,
            "is_demo": int(self.is_demo),
        }


@dataclass
class RiskScoreResult:
    """Detailed result from the risk scoring engine."""

    total_score: float
    risk_level: str
    severity_score: float
    error_rate_score: float
    latency_score: float
    affected_users_score: float
    business_impact_score: float
    explanation: str
    is_provisional: bool = False
    missing_factors: List[str] = field(default_factory=list)
    factor_weights_used: Dict[str, float] = field(default_factory=dict)


@dataclass
class RootCauseResult:
    """Output of the rule-based root-cause analysis."""

    suspected_cause: str
    signals: List[str]
    confidence: float          # 0.0 – 1.0
    confidence_label: str      # "High" | "Medium" | "Low"
    disclaimer: str = (
        "This is a rule-based diagnosis based on observable signals. "
        "It represents a hypothesis, not a verified root cause."
    )
    supporting_evidence: List[str] = field(default_factory=list)
    contradictory_evidence: List[str] = field(default_factory=list)
    missing_evidence: List[str] = field(default_factory=list)
    follow_up_questions: List[str] = field(default_factory=list)


@dataclass
class NLUAnalysisResult:
    """Output of the natural-language incident understanding engine."""

    summary: str
    primary_category: str
    confidence_label: str
    confidence_score: float
    ranked_categories: List[dict]
    plausible_causes: List[str]
    supporting_evidence: List[str]
    contradictory_evidence: List[str]
    missing_evidence: List[str]
    recommended_checks: List[str]
    follow_up_questions: List[str]
    is_insufficient_evidence: bool = False


@dataclass
class Recommendation:
    """A single remediation recommendation for an incident."""

    incident_id: str
    action: str
    reason: str
    expected_benefit: str
    risk_level: str
    requires_approval: bool
    verification_steps: List[str]
    rec_id: str = field(default_factory=lambda: f"REC-{uuid.uuid4().hex[:8].upper()}")
    status: str = "Pending"    # Pending | Approved | Rejected | Changes Requested
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def to_dict(self) -> dict:
        return {
            "rec_id": self.rec_id,
            "incident_id": self.incident_id,
            "action": self.action,
            "reason": self.reason,
            "expected_benefit": self.expected_benefit,
            "risk_level": self.risk_level,
            "requires_approval": int(self.requires_approval),
            "verification_steps": "|".join(self.verification_steps),
            "status": self.status,
            "created_at": self.created_at,
        }


@dataclass
class ApprovalRecord:
    """Records a human approval/rejection decision."""

    rec_id: str
    incident_id: str
    decision: str
    decision_maker: str
    comments: str
    approval_id: str = field(default_factory=lambda: f"APR-{uuid.uuid4().hex[:8].upper()}")
    decided_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def to_dict(self) -> dict:
        return {
            "approval_id": self.approval_id,
            "rec_id": self.rec_id,
            "incident_id": self.incident_id,
            "decision": self.decision,
            "decision_maker": self.decision_maker,
            "comments": self.comments,
            "decided_at": self.decided_at,
        }


@dataclass
class AuditEvent:
    """Append-only audit trail entry."""

    incident_id: str
    event_type: str            # status_change | approval | creation | update
    actor: str
    description: str
    event_id: str = field(default_factory=lambda: f"EVT-{uuid.uuid4().hex[:8].upper()}")
    occurred_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def to_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "incident_id": self.incident_id,
            "event_type": self.event_type,
            "actor": self.actor,
            "description": self.description,
            "occurred_at": self.occurred_at,
        }


@dataclass
class StatusHistory:
    """Records each status transition for an incident."""

    incident_id: str
    from_status: str
    to_status: str
    changed_by: str
    notes: str = ""
    history_id: str = field(default_factory=lambda: f"HST-{uuid.uuid4().hex[:8].upper()}")
    changed_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def to_dict(self) -> dict:
        return {
            "history_id": self.history_id,
            "incident_id": self.incident_id,
            "from_status": self.from_status,
            "to_status": self.to_status,
            "changed_by": self.changed_by,
            "notes": self.notes,
            "changed_at": self.changed_at,
        }
